"""Setting pack validation and campaign initialization with offline providers."""

import json
import shutil
from pathlib import Path

import pytest

from aigm.core import Entity
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers
from aigm.session import CampaignSession, fake_providers
from aigm.session.campaign import new_pack_entities
from aigm.session.settings import (
    SettingPack,
    SettingPackError,
    list_settings,
    load_setting,
    load_setting_pack,
)

SAMPLE = Path(__file__).parents[1] / "playtests" / "settings" / "brackenreach"


@pytest.fixture
def pack(tmp_path: Path) -> Path:
    return shutil.copytree(SAMPLE, tmp_path / "settings" / SAMPLE.name)


def test_loads_sample_pack(pack: Path) -> None:
    setting = load_setting_pack(pack)
    assert setting.id == "brackenreach" and setting.name == "Brackenreach"
    assert setting.start == "alderbank" and setting.picture == pack / "map.png"
    assert [(place.id, place.scale) for place in setting.places] == [
        ("mereward", "region"),
        ("alderbank", "location"),
        ("reedcross", "location"),
        ("east_landing", "area"),
    ]
    assert setting.places[1].attrs["position"] == {"x": 30, "y": 45}
    assert setting.job_examples[-1] == "hunt the pike that drags down ducks"
    assert setting.show_dots


@pytest.mark.parametrize(
    ("old", "new", "error"),
    [
        ('name = "Brackenreach"', 'name = ""', "name must be non-empty text"),
        ('start = "alderbank"', "start = 1", "start must be non-empty text"),
        ('start = "alderbank"', 'start = "alderbank"\ndots = "no"', "dots must be true or false"),
        ('  "hunt the pike that drags down ducks",', "  1,", "job_examples must be a list"),
        ('start = "alderbank"', 'start = "absent"', "start must name an existing place"),
        ('id = "mereward"', "", "place ID must be non-empty text"),
        ('id = "mereward"', 'id = "player"', "invalid place ID 'player'"),
        ('id = "reedcross"', 'id = "alderbank"', "entity 'alderbank' already exists"),
        ('name = "Mereward"', "", "mereward name must be non-empty text"),
        ('scale = "region"', "", "mereward: invalid scale None"),
        ('scale = "region"', 'scale = "room"', "mereward: invalid scale 'room'"),
        ('description = "Low hills', '# description = "Low hills', "mereward description"),
        (
            'description = "Low hills give way to a reed marsh where the river widens."',
            'description = "' + "word " * 61 + '"',
            "description must be at most 60 words",
        ),
        ('inside = "mereward"', 'inside = "absent"', "inside must reference an existing place"),
        ('inside = "mereward"', 'inside = "reedcross"', "strictly larger scale"),
        (
            'scale = "region"',
            'scale = "region"\ninside = "alderbank"',
            "inside would form a loop",
        ),
        (
            'inside = "alderbank"',
            'inside = "east_landing"',
            "inside would form a loop",
        ),
        (
            'id = "alderbank"\nname = "Alderbank"\nscale = "location"',
            'id = "alderbank"\nname = "Alderbank"\nscale = "area"',
            "an area cannot contain another area",
        ),
        ("x = 30, y = 45", "x = -1, y = 45", "x and y percentages"),
        ("x = 30, y = 45", "x = 30, y = 101", "x and y percentages"),
        ("x = 30, y = 45", "x = 30, y = true", "x and y percentages"),
        ("x = 30, y = 45", "x = 30, y = nan", "x and y percentages"),
        ("x = 30, y = 45", "x = 30", "x and y percentages"),
        ("x = 30, y = 45 }", "x = 30, y = 45 }\nitems = { Rope = 0 }", "alderbank: items"),
        ("x = 30, y = 45 }", 'x = 30, y = 45 }\nitems = { Rope = "2" }', "alderbank: items"),
        ('picture = "map.png"', 'picture = "missing.png"', "picture file 'missing.png'"),
        ('picture = "map.png"', 'picture = "../map.png"', "filename inside the pack folder"),
        ("x = 30, y = 45 }", 'x = 30, y = 45 }\nmap = "gone.png"', "alderbank map: picture file"),
    ],
)
def test_rejects_bad_pack_fields(pack: Path, old: str, new: str, error: str) -> None:
    manifest = pack / "setting.toml"
    original = manifest.read_text()
    assert old in original
    manifest.write_text(original.replace(old, new, 1))
    with pytest.raises(SettingPackError, match=error):
        load_setting_pack(pack)


def test_missing_place_list_is_invalid(pack: Path) -> None:
    (pack / "setting.toml").write_text('name = "Empty"\n')
    with pytest.raises(SettingPackError, match="places must be a list"):
        load_setting_pack(pack)


def test_optional_pack_fields_and_position_bounds(pack: Path) -> None:
    manifest = pack / "setting.toml"
    text = manifest.read_text()
    manifest.write_text(
        text.replace('start = "alderbank"\n', "")
        .replace('picture = "map.png"\n', "")
        .replace("position = { x = 56, y = 33 }\n", "")
        .replace("x = 30, y = 45", "x = 0, y = 100")
    )
    setting = load_setting_pack(pack)
    assert setting.start is None and setting.picture is None
    assert "position" not in setting.places[0].attrs
    assert setting.places[1].attrs["position"] == {"x": 0, "y": 100}


def test_load_and_discovery_failures_are_clear(pack: Path, tmp_path: Path) -> None:
    broken = pack.parent / "broken"
    broken.mkdir()
    with pytest.raises(SettingPackError, match="Invalid setting ID"):
        load_setting("../outside", tmp_path)
    packs, errors = list_settings(tmp_path)
    assert [setting.id for setting in packs] == ["brackenreach"]
    assert errors == ["Setting 'broken' is missing its setting.toml."]
    (broken / "setting.toml").write_text("name = [")
    with pytest.raises(SettingPackError, match="Setting 'broken': Invalid value"):
        load_setting("broken", tmp_path)


def test_map_picture_must_match_its_raster_file_type(pack: Path) -> None:
    (pack / "map.png").write_bytes(b"<h1>Not a map</h1>")
    with pytest.raises(SettingPackError, match="must be a PNG, JPEG, GIF, or WebP image"):
        load_setting_pack(pack)


def test_picture_cannot_link_out_of_pack(pack: Path, tmp_path: Path) -> None:
    picture = pack / "map.png"
    outside = tmp_path / "outside.png"
    picture.rename(outside)
    picture.symlink_to(outside)
    with pytest.raises(SettingPackError, match="picture file 'map.png'"):
        load_setting_pack(pack)


def test_campaign_without_setting(tmp_path: Path) -> None:
    path = tmp_path / "campaign.sqlite3"
    session = CampaignSession.create(path, "simple_d6", "Ash", providers_factory=fake_providers)
    reopened = CampaignSession.open(path, providers_factory=fake_providers)
    assert session.setting is reopened.setting is None
    scene = reopened.scene_snapshot()
    assert scene.location is None
    assert [entity.id for entity in scene.entities] == ["player"]


def test_campaign_copies_places_and_resumes_with_the_same_setting(
    pack: Path, tmp_path: Path
) -> None:
    path = tmp_path / "campaign.sqlite3"
    session = CampaignSession.create(
        path,
        "simple_d6",
        "Ash",
        providers_factory=fake_providers,
        setting_id=pack.name,
        data_dir=tmp_path,
    )
    scene = session.scene_snapshot()
    assert scene.turn == 0
    assert scene.location is not None and scene.location.id == "alderbank"
    assert [place.id for place in scene.place_chain] == ["alderbank", "mereward"]
    assert len(scene.entities) == 8  # four places, the player and the pack's people (#231)
    with MemoryStore(path) as store:
        assert store.campaign_setting_id() == pack.name
        _, _, _, state = store.load_campaign()
        assert state.has_map
        assert state.entities["alderbank"].attrs["position"] == {"x": 30, "y": 45}
        assert store.retrieve(state.scene, "Reedcross", k=8).hits[0].entity.id == "reedcross"

    session.play_turn("I look around.")
    manifest = pack / "setting.toml"
    manifest.write_text(
        manifest.read_text()
        .replace('name = "Alderbank"', 'name = "Renamed"')
        .replace('start = "alderbank"', 'start = "reedcross"')
    )
    reopened = CampaignSession.open(path, providers_factory=fake_providers, data_dir=tmp_path)
    assert reopened.setting is not None and reopened.setting.id == pack.name
    assert reopened.scene_snapshot() == session.scene_snapshot()
    assert reopened.scene_snapshot().place_chain[0].name == "Alderbank"

    pack.rename(pack.with_name("moved"))
    with pytest.raises(SettingPackError, match="Setting 'brackenreach' is missing"):
        CampaignSession.open(path, providers_factory=fake_providers, data_dir=tmp_path)


def test_bad_setting_does_not_create_campaign(tmp_path: Path) -> None:
    path = tmp_path / "campaign.sqlite3"
    with pytest.raises(SettingPackError, match="Setting 'missing' is missing"):
        CampaignSession.create(
            path,
            "simple_d6",
            "Ash",
            providers_factory=fake_providers,
            setting_id="missing",
            data_dir=tmp_path,
        )
    assert not path.exists()


@pytest.mark.parametrize("mapped", [True, False])
def test_region_creation_respects_map_after_reopening(
    pack: Path, tmp_path: Path, mapped: bool
) -> None:
    if not mapped:
        manifest = pack / "setting.toml"
        manifest.write_text(manifest.read_text().replace('picture = "map.png"\n', ""))
    path = tmp_path / "campaign.sqlite3"
    CampaignSession.create(
        path,
        "simple_d6",
        "Ash",
        providers_factory=fake_providers,
        setting_id=pack.name,
        data_dir=tmp_path,
    )

    def scripted(_text: str) -> Providers:
        usage = Usage(0, 0, 0)
        extraction = {
            "deltas": [
                {
                    "op": "create",
                    "target": "other_region",
                    "value": {
                        "kind": "place",
                        "scale": "region",
                        "description": "Beyond the hills.",
                    },
                },
            ],
            "scene": {"location": "other_region", "came_along": []},
        }
        return Providers(
            FakeProvider([Completion('{"kind":"freeform"}', usage)]),
            FakeProvider([Completion("You enter the land beyond the hills.", usage)]),
            FakeProvider([Completion(json.dumps(extraction), usage)]),
        )

    session = CampaignSession.open(path, providers_factory=scripted, data_dir=tmp_path)
    result = session.play_turn("I travel beyond the hills.")
    assert result.location is not None
    assert result.location.id == ("alderbank" if mapped else "other_region")
    assert (
        any(entity.id == "other_region" for entity in session.scene_snapshot().entities) != mapped
    )
    if mapped:
        assert "a mapped setting cannot add a region" in result.rejected[0].reason
    else:
        assert result.rejected == ()


def test_running_campaign_gains_new_pack_places_on_load(pack: Path, tmp_path: Path) -> None:
    path = tmp_path / "campaign.sqlite3"
    CampaignSession.create(
        path,
        "simple_d6",
        "Ash",
        providers_factory=fake_providers,
        setting_id=pack.name,
        data_dir=tmp_path,
    )
    manifest = pack / "setting.toml"
    # The town comes before its region, so it must be copied parent-first (D-141).
    manifest.write_text(
        manifest.read_text().replace('name = "Alderbank"', 'name = "Renamed"')
        + '\n[[places]]\nid = "saltgate"\nname = "Saltgate"\nscale = "location"\n'
        'inside = "saltmarch"\ndescription = "A walled salt town."\n'
        '\n[[places]]\nid = "saltmarch"\nname = "Saltmarch"\nscale = "region"\n'
        'description = "Grey flats where the sea comes in."\n'
        '\n[[people]]\nid = "brin"\nname = "Brin"\ndescription = "A salt carter."\n'
        'home = "saltgate"\n'
    )

    def scripted(_text: str) -> Providers:
        usage = Usage(0, 0, 0)
        extraction = {"deltas": [], "scene": {"location": "saltgate", "came_along": []}}
        return Providers(
            FakeProvider([Completion('{"kind":"freeform"}', usage)]),
            FakeProvider([Completion("You reach Saltgate.", usage)]),
            FakeProvider([Completion(json.dumps(extraction), usage)]),
        )

    session = CampaignSession.open(path, providers_factory=scripted, data_dir=tmp_path)
    assert session.play_turn("I ride to Saltgate.").location.id == "saltgate"
    with MemoryStore(path) as store:
        _, _, _, state = store.load_campaign()
        assert list(state.entities)[-3:] == ["saltmarch", "saltgate", "brin"]
        assert state.entities["alderbank"].attrs["name"] == "Alderbank"  # left as it was
    reopened = CampaignSession.open(path, providers_factory=fake_providers, data_dir=tmp_path)
    assert [p.id for p in reopened.scene_snapshot().place_chain] == ["saltgate", "saltmarch"]


def test_a_person_may_name_the_foe_sheet_they_fight_with(pack: Path) -> None:
    manifest = pack / "setting.toml"
    person = '\n[[people]]\nid = "brin"\nname = "Brin"\nhome = "alderbank"\nfights_as = '
    text = manifest.read_text()
    manifest.write_text(text + person + '"reeve"\n')
    assert load_setting_pack(pack).people[-1].attrs["fights_as"] == "reeve"
    manifest.write_text(text + person + "3\n")
    with pytest.raises(SettingPackError, match="fights_as"):
        load_setting_pack(pack)


def test_a_person_may_be_a_captain(pack: Path) -> None:
    manifest = pack / "setting.toml"
    text = manifest.read_text() + '\n[[people]]\nid = "brin"\nname = "Brin"\n'
    text += 'home = "alderbank"\n[people.captain]\ntemper = "bold"\nvision = "a free port"\n'
    manifest.write_text(text + 'ambition = "free"\n')
    assert load_setting_pack(pack).people[-1].attrs["captain"]["ship"] == 1
    manifest.write_text(text + 'ambition = "tea"\n')
    with pytest.raises(SettingPackError, match="ambition"):
        load_setting_pack(pack)


def test_a_place_may_have_works(pack: Path) -> None:
    manifest = pack / "setting.toml"
    text = manifest.read_text() + '\n[[places]]\nid = "cove"\nname = "Cove"\nscale = "location"\n'
    text += 'description = "Mud."\n[[places.works]]\nid = "quay"\nname = "a quay"\nsuits = []\n'
    text += 'done = "Stone."\nnews = "a quay"\n'
    manifest.write_text(text + "price = 500\n")
    (cove,) = [p for p in load_setting_pack(pack).places if p.id == "cove"]
    assert cove.attrs["works"][0]["price"] == 500
    manifest.write_text(text + "price = 0\n")
    with pytest.raises(SettingPackError, match="price"):
        load_setting_pack(pack)


def test_a_grown_pack_skips_places_under_a_made_up_place_with_the_same_id() -> None:
    region = Entity("saltmarch", "place", {"scale": "region"})
    town = Entity("saltgate", "place", {"scale": "location", "inside": "saltmarch"})
    shop = Entity("salt_shop", "place", {"scale": "area", "inside": "saltgate"})
    brin = Entity("brin", "character", {"name": "Brin", "home": "saltgate"})
    pack = SettingPack("vale", "Vale", (region, town, shop), None, None, people=(brin,))
    assert new_pack_entities(pack, {"saltmarch": True}) == []
    assert [e.id for e in new_pack_entities(pack, {"saltmarch": False})] == [
        "saltgate",
        "salt_shop",
        "brin",
    ]


def test_a_quest_can_lead_beyond_the_map(pack: Path, tmp_path: Path) -> None:
    """Andreas's example (D-141): from a border town, travel days away to an old temple,
    passing a small village on the way. Both are saved beyond the map."""
    path = tmp_path / "campaign.sqlite3"
    CampaignSession.create(
        path,
        "simple_d6",
        "Ash",
        providers_factory=fake_providers,
        setting_id=pack.name,
        data_dir=tmp_path,
    )
    new = {"kind": "place", "scale": "location", "beyond": True}
    steps = [
        ("hollin", "A small village on the road east.", "hollin"),
        ("old_temple", "A ruined temple four days east.", "old_temple"),
    ]

    def scripted(_text: str) -> Providers:
        usage = Usage(0, 0, 0)
        pid, description, where = steps.pop(0)
        extraction = {
            "deltas": [
                {"op": "create", "target": pid, "value": {**new, "description": description}}
            ],
            "scene": {"location": where, "came_along": []},
        }
        return Providers(
            FakeProvider([Completion('{"kind":"freeform"}', usage)]),
            FakeProvider([Completion("The road runs on.", usage)]),
            FakeProvider([Completion(json.dumps(extraction), usage)]),
        )

    session = CampaignSession.open(path, providers_factory=scripted, data_dir=tmp_path)
    assert session.play_turn("We set out east.").location.id == "hollin"
    result = session.play_turn("We go on to the temple.")
    assert result.location.id == "old_temple" and result.rejected == ()
    view = session.map_view()
    assert view is not None and [p.id for p in view.found] == ["old_temple", "hollin"]
    assert [p.id for p in session.scene_snapshot().place_chain] == ["old_temple"]

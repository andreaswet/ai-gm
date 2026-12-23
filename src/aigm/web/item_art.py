"""Which picture in ``static/items/`` shows a thing, by the words in its name (D-248).

The pictures are plain period objects, not one per item of a game. The first row with a word
of the name wins, so particular things stand before general ones; a name with none of the
words shows by its kind, or as a tied bundle.
"""

from __future__ import annotations

import re

from aigm.session.inventory import HeroGear

WORDS = tuple(
    (art, frozenset(words.split()))
    for art, words in (
        # What holds or carries, before what it is made of.
        ("messkit", "mess cutlery plate bowl"),
        ("medkit", "medical medicine kit healer bandage bandages surgeon"),
        ("fishing_rod", "fishing"),
        ("flint_steel", "flint tinderbox tinder"),
        ("lantern", "lantern lamp oil"),
        ("candle", "candle candles taper"),
        ("torch", "torch torches"),
        ("bedroll", "blanket bedroll pillow hammock"),
        ("chest", "chest coffer strongbox trunk"),
        ("backpack", "backpack rucksack pack"),
        ("satchel", "satchel bag purse"),
        ("bandolier", "bandolier belt"),
        ("bucket", "bucket pail"),
        ("barrel", "barrel keg cask powder"),
        ("dinghy", "dinghy boat canoe raft"),
        ("jar", "jar fish"),
        ("flute", "flute whistle"),
        # Weapons.
        ("bottle_broken", "broken-bottle"),
        ("belaying_pin", "belaying"),
        ("marlinspike", "marlinspike spike awl"),
        ("harpoon", "harpoon"),
        ("grapnel", "grappling grapnel"),
        ("throwing_knives", "throwing stars"),
        ("darts", "dart darts needle"),
        ("grenade", "grenade bomb smoke"),
        ("firepot", "firepot fire stink pot"),
        ("blunderbuss", "blunderbuss boomstick scattergun shotgun cannon"),
        ("musket", "musket rifle"),
        ("pistol", "pistol flintlock gun"),
        ("shot", "shot bullets bullet balls ammunition"),
        ("machete", "machete"),
        ("cleaver", "cleaver"),
        ("rapier", "rapier smallsword foil"),
        ("cutlass", "cutlass scimitar sabre saber"),
        ("broadsword", "broadsword longsword sword blade"),
        ("axe", "axe axes hatchet tomahawk"),
        ("pike", "pike spear halberd lance bayonet"),
        ("dagger", "dagger stiletto"),
        ("knife", "knife"),
        ("hook", "hook"),
        ("whip", "whip tails"),
        ("chain", "chain chains manacles"),
        ("anchor", "anchor"),
        ("net", "net"),
        ("plank", "plank mast oar board"),
        ("bone_club", "bone"),
        ("club", "club cudgel mace staff"),
        ("tentacle", "tentacle tentacles tendril skin"),
        ("claw", "claw claws bite beak fang fangs tooth teeth talon pincer pincher"),
        # Curiosities.
        ("skull", "skull"),
        ("idol", "idol figurine statue head"),
        ("tablet", "tablet stone"),
        ("conch", "conch shell shells scales"),
        ("cross", "cross holy symbol crucifix amulet talisman"),
        ("crown", "crown tiara"),
        ("chalice", "chalice cup goblet grail"),
        ("necklace", "necklace beads"),
        ("gem", "ring gem jewel heart ruby pearl diamond emerald"),
        ("coins", "coin coins obol doubloon silver gold"),
        ("dice", "dice die"),
        ("feather", "feather"),
        # Papers and instruments.
        ("map", "map chart"),
        ("quill", "quill ink parchment art"),
        ("letter", "letter marque note deed"),
        ("book", "book books pages scripture journal diary codex"),
        ("compass", "compass"),
        ("spyglass", "spyglass telescope"),
        ("watch", "watch clock"),
        ("fiddle", "fiddle violin banjo guitar mandolin lute hurdy-gurdy"),
        ("concertina", "concertina accordion"),
        ("drum", "drum"),
        ("horn", "horn bugle"),
        # Stores and tools.
        ("rum", "rum bottle flask wine brandy grog whisky whiskey ale"),
        ("vial", "vial potion elixir poison tonic"),
        ("herbs", "herbs herb spices flowers"),
        ("ration", "ration rations meat food bread biscuit hardtack cheese provisions"),
        ("pipe", "pipe tobacco"),
        ("hammer", "hammer nails"),
        ("shovel", "shovel spade"),
        ("whetstone", "whetstone"),
        ("key", "key keys"),
        ("tools", "tools tool file picks pick lockpicks crowbar"),
        ("rope_coil", "rope line cord"),
        ("tent", "tent tarp canvas"),
        ("cloak", "cloak cape"),
        ("cage", "bird parrot cat dog hawk crab lizard monkey rat snake pet cage"),
    )
)
CLOTHES = tuple(
    (art, frozenset(words.split()))
    for art, words in (
        ("plate", "plate breastplate cuirass"),
        ("chain_shirt", "chain mail ring rings"),
        ("hide", "hide fur furs pelt"),
        ("leather", "leather padded gambeson"),
        ("rags", "rags tatters"),
        ("uniform", "uniform"),
        ("coat", "fancy coat fine silk suit"),
        ("shirt", ""),
    )
)
HATS = tuple(
    (art, frozenset(words.split()))
    for art, words in (
        ("morion", "morion helm helmet cap iron steel"),
        ("wig", "wig"),
        ("bandanna", "bandanna scarf kerchief"),
        ("cavalier", "cavalier feathered"),
        ("bicorne", "bicorne"),
        ("tricorne_fancy", "fancy"),
        ("tricorne", "tricorne"),
        ("hat_plain", ""),
    )
)
HELD = frozenset(
    "anchor axe belaying_pin blunderbuss bone_club bottle_broken broadsword chain cleaver club"
    " cutlass dagger darts firepot grapnel grenade harpoon hook knife machete marlinspike musket"
    " net pike pistol plank rapier throwing_knives whip".split()
)
"""What the figure can be shown with in its fist; a bite or a claw is no tool."""
KINDS = {"Gun": "pistol", "Weapon": "cutlass", "Ranged weapon": "throwing_knives", "Relic": "idol"}


def art_of(name: str, kind: str = "") -> str:
    """The picture's name for a thing, by its name and the kind the ruleset gives it."""
    words = set(re.findall(r"[a-z-]+", name.lower()))
    if {"broken", "bottle"} <= words:
        words.add("broken-bottle")
    table = HATS if kind == "Hat" else CLOTHES if kind in ("Armor", "Clothes") else WORDS
    for art, known in table:
        if words & known or not known:
            return art
    return KINDS.get(kind.split(",")[0], "bundle")


def layers(hero: HeroGear) -> tuple[str, ...]:
    """The pictures that dress the figure, from the back to the front: the body in its
    clothes, the thing in its fist, the hat."""
    worn = {p.id: art_of(p.item.name, p.item.kind) for p in hero.page.body if p.item}
    out = [f"body-{worn.get('chest', 'bare')}"]
    if worn.get("hand") in HELD:
        out.append(f"held-{worn['hand']}")
    if "head" in worn:
        out.append(f"hat-{worn['head']}")
    return tuple(out)


def short_names(heroes: dict[str, str]) -> dict[str, str]:
    """The first word of each hero's name, for under their face; all of it when two share
    that word."""
    first = {id: (name.split() or [name])[0] for id, name in heroes.items()}
    words = list(first.values())
    return {id: first[id] if words.count(first[id]) == 1 else heroes[id] for id in heroes}

"""Sea shanties (D-123, issue #485).

A crew knows some songs (``shanties`` on the ship block). Each day it can sing as many as
1 + the captain's Spirit: a crew skill test against the sea's DR. A success works the
song's effect and counts against the day; a failure sounds dreadful, does nothing, and
that song can't be sung again for an hour. On a 1 or a 20 the GM decides what more comes
of it. What a song does is its ``effect``, set in the pack:

- ``luck``: the ship gains ``roll`` luck, spent by code to carry a ship test that fell
  short by no more than a point of luck lowers a DR.
- ``mend``: the ship regains ``roll`` HP; with ``guns``, misfired guns work again.
- ``note``: only its words, for the GM (such as not getting lost today).
- ``winds``: roll on the changing-winds table again (a sea fight with the wind rules).
- ``hard_to_hit``: attacks on this ship are ``amount`` DR harder until the fight ends.
- ``foe_skill``: one enemy ship's crew skill changes by ``amount`` for ``roll`` rounds.
- ``wind_side``: the wind blows from the chosen ``side`` for ``roll`` hours.
- ``attack_dr``: this ship's attacks change DR by ``amount`` for ``roll`` rounds.
- ``speed``: the ship's speed changes by ``amount`` for ``roll`` hours.
- ``morale``: morale tests change by ``amount`` until the day ends; with ``loyal``, a
  failed test that day is a surrender, never a mutiny.
- ``wave``: one enemy ship is pushed a hex toward ``side`` and loses ``roll`` HP.
"""

from __future__ import annotations

from aigm.dice import Dice
from aigm.ruleset import JSON, IntentError
from aigm_d20_dr import hexes, seafight, sheet, voyage, yard
from aigm_d20_dr.sea import Sea, Shanty
from aigm_d20_dr.sheet import DAY, HOUR, Changes

FIGHT_ONLY = ("winds", "hard_to_hit", "foe_skill", "wind_side", "wave")
TARGETED = ("foe_skill", "wave")


def find(sea: Sea, asked: object) -> Shanty | None:
    wanted = str(asked or "").strip().casefold()
    return next(
        (s for s in sea.shanties.values() if wanted in (s.id.casefold(), s.name.casefold())),
        None,
    )


def learn(sea: Sea, changes: Changes, ship: str, block: JSON, asked: object) -> None:
    song = find(sea, asked)
    if song is None:
        raise IntentError(f"shanty is one of {', '.join(sea.shanties) or 'none in this game'}")
    known = list(block.get("shanties") or [])
    if song.id in known:
        raise IntentError(f"the crew already knows {song.name}")
    held = dict(changes[ship].get("ship") or {})
    changes.set(ship, "ship", {**held, "shanties": [*known, song.id]})
    changes.notes.append(f"The crew learns {song.name}.")


def most_songs(changes: Changes, pcs: list[str]) -> int:
    """How many songs the crew can sing a day: 1 + the captain's Spirit."""
    captain = next((pc for pc in pcs if changes[pc].get("captain") is True), None)
    spirit = sheet.ability(changes[captain], "spirit", changes.clock) if captain else 0
    return max(0, 1 + spirit)


def sing(
    sea: Sea,
    changes: Changes,
    ship: str,
    block: JSON,
    pcs: list[str],
    params: JSON,
    dice: Dice,
    sail: seafight.Sail | None,
    by: str | None = None,
) -> bool:
    """The crew sings a shanty it knows; whether the song works."""
    song = find(sea, params.get("shanty"))
    if song is None or song.id not in (block.get("shanties") or ()):
        known = ", ".join(block.get("shanties") or ()) or "none yet"
        raise IntentError(f"the crew knows these shanties: {known}")
    clock, notes = changes.clock, changes.notes
    songs = dict(block.get("songs") or {})
    if songs.get("day") != clock // DAY:
        songs = {"day": clock // DAY, "sung": 0, "hushed": songs.get("hushed") or {}}
    if int((songs.get("hushed") or {}).get(song.id, 0)) > clock:
        raise IntentError(f"{song.name} can't be sung again until an hour has passed")
    if int(songs.get("sung", 0)) >= most_songs(changes, pcs):
        raise IntentError("the crew has sung all the songs it can today")
    target, side = _check(song, sail, params)
    skill = voyage.skill_now(sea, block, clock)[0]
    (d20,) = dice.roll(1, 20, label=f"shanty {song.name}", by=by)
    ok = d20 == 20 or (d20 != 1 and d20 + skill >= sea.dr)
    notes.append(f"{song.name}: d20 {d20} + {skill} = {d20 + skill} vs DR {sea.dr}")
    if not ok:
        songs["hushed"] = {**(songs.get("hushed") or {}), song.id: clock + HOUR}
        _keep_songs(changes, ship, songs)
        notes.append(f"{song.name} sounds dreadful: no effect, and not again for an hour.")
        return False
    songs["sung"] = int(songs.get("sung", 0)) + 1
    _keep_songs(changes, ship, songs)
    _effect(song, block, changes, ship, dice, sail, target, side, by=by)
    if song.text:
        notes.append(song.text)
    if d20 in (1, 20):
        notes.append(f"A natural {d20}: the GM decides what more comes of the song.")
    return True


def _keep_songs(changes: Changes, ship: str, songs: JSON) -> None:
    changes.set(ship, "ship", {**dict(changes[ship].get("ship") or {}), "songs": songs})


def _check(song: Shanty, sail: seafight.Sail | None, params: JSON) -> tuple[str | None, int]:
    """What a song needs, checked before the crew sings: a fight, a target, a side."""
    if song.effect in FIGHT_ONLY and sail is None:
        raise IntentError(f"{song.name} is sung in a sea fight")
    if song.effect in ("winds", "wind_side") and sail is not None and "wind" not in sail.fight:
        raise IntentError("this sea fight is played without the wind rules")
    side = params.get("side")
    if song.effect in ("wind_side", "wave") and side not in hexes.FACINGS:
        raise IntentError(f"side is one of {', '.join(hexes.FACINGS)}")
    target = params.get("target")
    if song.effect in TARGETED:
        assert sail is not None
        foes = [f for f in sail.fight["foes"] if sail.afloat(f)]
        if target is None and len(foes) == 1:
            target = foes[0]
        if target not in foes:
            raise IntentError("name the enemy ship the song is aimed at (target)")
    return (target if isinstance(target, str) else None), (
        hexes.FACINGS.index(side) if side in hexes.FACINGS else 0
    )


def _effect(
    song: Shanty,
    block: JSON,
    changes: Changes,
    ship: str,
    dice: Dice,
    sail: seafight.Sail | None,
    target: str | None,
    side: int,
    by: str | None = None,
) -> None:
    notes, clock, name = changes.notes, changes.clock, changes.name(ship)
    rolled = sheet.roll(dice, song.roll, song.name, by=by) if song.roll is not None else 0
    held = dict(changes[ship].get("ship") or {})
    if song.effect == "luck":
        changes.set(ship, "ship", {**held, "luck": int(held.get("luck", 0)) + rolled})
        notes.append(f"{name} gains {rolled} luck.")
    elif song.effect == "mend":
        hp = min(block["max_hp"], block["hp"] + rolled)
        changes.set(ship, "ship", {**held, "hp": hp, **({"misfired": []} if song.guns else {})})
        notes.append(
            f"{name} is mended to {hp} HP" + (", and the guns work." if song.guns else ".")
        )
    elif song.effect == "speed":
        yard.add_boon(changes, ship, "speed", song.amount, clock + rolled * HOUR)
        notes.append(f"{name}'s speed {song.amount:+d} for {rolled} hour(s).")
    elif song.effect == "morale":
        end = (clock // DAY + 1) * DAY
        yard.add_boon(changes, ship, "morale", song.amount, end)
        if song.loyal:
            yard.add_boon(changes, ship, "loyal", 1, end)
        notes.append(
            f"Morale tests {song.amount:+d}"
            + (", and the crew won't mutiny," if song.loyal else "")
            + " until the day ends."
        )
    elif song.effect == "attack_dr":
        yard.add_boon(changes, ship, "attack_dr", song.amount, clock + rolled)
        notes.append(f"{name}'s attacks DR {song.amount:+d} for {rolled} round(s).")
    elif sail is not None:
        _in_fight(song, sail, ship, target, side, rolled)


def _in_fight(
    song: Shanty, sail: seafight.Sail, ship: str, target: str | None, side: int, rolled: int
) -> None:
    changes, clock = sail.changes, sail.changes.clock
    notes = changes.notes
    if song.effect == "winds":
        seafight.change_winds(sail)
    elif song.effect == "hard_to_hit":
        sail.fight["guarded"] = {**(sail.fight.get("guarded") or {}), ship: song.amount}
        notes.append(f"Attacks on {changes.name(ship)} DR {song.amount:+d} until the fight ends.")
    elif song.effect == "wind_side":
        sail.fight["wind"], sail.fight["wind_held_until"] = side, clock + rolled * HOUR
        notes.append(f"The wind blows from the {hexes.FACINGS[side]} for {rolled} hour(s).")
    elif target is not None and song.effect == "foe_skill":
        yard.add_boon(changes, target, "skill", song.amount, clock + rolled)
        notes.append(f"{changes.name(target)}'s crew skill {song.amount:+d} for {rolled} round(s).")
    elif target is not None and song.effect == "wave":
        spot = sail.spot(target)
        to = hexes.neighbour(seafight._hex(spot), side)
        if sail.board().is_open(to) and to not in sail.taken(target):
            spot["at"] = hexes.hex_name(to)
            notes.append(f"A wave drives {changes.name(target)} a hex {hexes.FACINGS[side]}.")
        sail.hurt(target, rolled, "The wave", one=True)

"""What a spell that works does to its targets (D-101, issue #385): damage, healing, push
and test-or-harm. Lasting effects come with issue #386."""

from __future__ import annotations

from typing import TYPE_CHECKING

from aigm.core.delta import FIGHT_TARGET
from aigm.ruleset import JSON, Action, IntentError, Resolution, StateDelta
from aigm_d20 import arcana, hazards, lasting, treasure
from aigm_d20 import fight as fights
from aigm_d20.magic import Spell

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm_d20 import D20, _Changes

EFFECTS = (
    "damage", "heal", "push", "test_harm", "hold", "resist", "boost", "ward", "dispel",
    "transfer", "summon", "resurrect", "bind", "charge", "permanence",
)  # fmt: skip
"""Spell effects this module carries out."""
HOSTILE = ("damage", "push", "test_harm", "hold", "resist")
"""Effects a ward weakens."""
SELF = ("heal", "boost", "ward", "dispel", "summon", "bind", "charge", "permanence")
"""Effects cast on the caster when no one else is named."""
CHAIN_METERS = 2
"""How far a chain jumps from one target to the next."""


def targets(rules: D20, spell: Spell, action: Action, state: JSON) -> list[str]:
    """Who the spell is aimed at: the named target, extra targets for spare power levels, and
    for an area spell everyone the GM names as caught."""
    params, actor = action.params, action.actor
    out: list[str] = []
    target = params.get("target")
    if isinstance(target, str):
        out.append(target)
    if spell.extra_targets:
        also = params.get("also") or []
        if not isinstance(also, list) or len(also) > _power(params) - 1:
            raise IntentError(f"{spell.name} can hit one more target for each level beyond 1")
        out += [a for a in also if isinstance(a, str)]
    if spell.area:
        caught = params.get("targets") or []
        if not isinstance(caught, list):
            raise IntentError("the targets an area spell catches must be a list of IDs")
        out += [c for c in caught if isinstance(c, str) and c != actor]
    out = list(dict.fromkeys(out))
    present = (state.get("scene") or {}).get("present", [])
    for eid in out:
        if eid not in state["entities"] or eid not in present:
            raise IntentError(f"{eid!r} isn't here")
    if spell.effect in SELF and not out and not spell.others_only:
        out = [actor]
    if spell.others_only and actor in out:
        raise IntentError(f"{spell.name} can't be cast on the caster")
    if not out:
        raise IntentError(f"{spell.name} needs a target")
    return out


def _power(params: JSON) -> int:
    power = params.get("power")
    return power if isinstance(power, int) else 1


def _no_effect(spell: Spell, char: JSON) -> str:
    """Why the spell does nothing to this target, or ``""``."""
    if spell.only and not set(spell.only) & set(char.get("nature") or []):
        return f"works only on {' or '.join(spell.only)}"
    if spell.creatures and char.get("creature", "humanoid") not in spell.creatures:
        return f"works only on {' or '.join(spell.creatures)} creatures"
    if spell.not_monsters and char.get("creature") == "monster":
        return "has no effect on monsters"
    if spell.not_sizes and char.get("size") in spell.not_sizes:
        return f"has no effect on something {char.get('size')}"
    return ""


def apply(
    rules: D20, action: Action, state: JSON, resolution: Resolution, dice: Dice
) -> Resolution:
    from aigm_d20 import _applied, _Changes, _size, _top

    details = dict(resolution.details)
    spell = rules.pack.spells[details["spell"]["name"]]
    if spell.effect not in EFFECTS:
        return Resolution(resolution.success, resolution.summary, resolution.deltas, details)
    now = _applied(state, resolution.deltas)
    changes = _Changes(now)
    fight = now.get("fight")
    power, party = details["spell"]["power"], set(state.get("party") or [])
    dragon = details.get("natural") == 1
    aimed = details.get("aimed") or []
    rows: list[JSON] = []
    harm: list[JSON] = []
    count, sides = spell.dice or (0, 0)
    # Power spent on more targets doesn't strengthen the dice (#458 keeps this for tables).
    level = power - (len(aimed) - 1 if spell.extra_targets and aimed else 0)
    if spell.level_dice:  # the pack's dice for this power level (#458)
        count, sides = _level_dice(spell, level)
    elif not spell.fixed_dice:
        count += power - 1 - (len(aimed) - 1 if spell.extra_targets and aimed else 0)
    stop_chain = False
    for i, eid in enumerate(aimed):
        char, name = changes[eid], changes.name(eid)
        row: JSON = {"id": eid, "name": name}
        rows.append(row)
        if why := _no_effect(spell, char):
            row["note"] = f"{spell.name} {why}"
            stop_chain = stop_chain or i == 0
            continue
        lower = lasting.ward(char) if spell.effect in HOSTILE and eid != action.actor else 0
        if lower >= power:
            row["note"] = f"a ward on {name} stops {spell.name}"
            stop_chain = stop_chain or i == 0
            continue
        if spell.effect in HOSTILE and fight is not None:
            how = _defence(action, spell, eid, i, details)
            if how is not None:
                fight, rolled = _defend(
                    rules, fight, changes, eid, how, dragon, dice, eid not in party
                )
                if rolled is not None:
                    row["defence"] = {"how": how, "roll": rolled[0], "target": rolled[1]}
                    if rolled[2]:
                        row["defended"] = True
                        stop_chain = stop_chain or i == 0
                        continue
        if spell.effect == "heal":
            row.update(_heal(rules, spell, changes, eid, count, sides, dice, by=action.actor))
            continue
        if spell.effect in arcana.EFFECTS:
            fight = arcana.land(rules, spell, changes, action, now, eid, power, fight, dice, row)
            continue
        if spell.effect == "transfer":
            row.update(_transfer(changes, action, eid, count, sides, dice))
            continue
        if spell.effect in ("hold", "resist", "boost", "ward", "dispel"):
            if lower:
                row["warded"] = lower
            fight = lasting.land(
                rules, spell, changes, action.actor, eid, power - lower, fight, dice, row,
                eid in party,
            )  # fmt: skip
            continue
        if spell.effect == "test_harm":
            skill = spell.skill or ""
            _, chance = rules._target(char, skill, name, npc=eid not in party)
            banes = rules._condition_banes(char, rules.pack.skills.get(skill, ""), skill)
            from aigm_d20 import roll_under

            boons = treasure.item_boons(char, skill, changes.found)
            test = roll_under(chance, boons, banes, dice, f"{name} {skill}", by=eid)
            row["test"] = {"skill": skill, "roll": test.kept, "target": chance}
            if test.success:
                continue
        mine, own_sides = count - lower, sides
        if spell.level_dice:  # a ward lowers the power level, then the table applies
            mine, own_sides = _level_dice(spell, level - lower) if level > lower else (0, sides)
        raw = (
            sum(dice.roll(mine, own_sides, label=f"{spell.name} on {name}", by=action.actor))
            if mine > 0
            else 0
        )
        if spell.effect == "push":
            row["meters"] = raw
            if fight is not None and eid in fight.get("cards", {}) and eid not in party:
                fight = fights.with_distance(fight, eid, fights.distance(fight, eid) + raw)
            if spell.prone and fight is not None and eid in fight.get("cards", {}):
                fight = fights.with_prone(fight, eid, True)
                row["prone"] = True
        _damage(rules, spell, changes, eid, raw, row, harm, eid in party)
        if spell.effect == "damage":
            _after_hit(rules, spell, changes, action.actor, eid, power, dice, row)
    if spell.chain and spell.effect == "damage" and aimed and not stop_chain and fight:
        rows += _chain(
            rules, spell, changes, fight, aimed, power, harm, party, dice, by=action.actor
        )
    for row in rows:
        if "damage" in row:
            row["size"] = _size(row["damage"], _top(changes[row["id"]]))
    deltas = [*resolution.deltas, *changes.deltas]
    if fight is not None and fight != now.get("fight"):
        deltas.append(StateDelta("set", FIGHT_TARGET, "", fight))
    details["spell_rows"] = rows
    if harm:
        details["harm"] = [*details.get("harm", []), *harm]
    return Resolution(resolution.success, resolution.summary, deltas, details)


def _defence(action: Action, spell: Spell, eid: str, i: int, details: JSON) -> str | None:
    """How a foe meets the spell: the GM's pick for the main target (asked like a strike's),
    a dodge for those the GM says try one in an area."""
    if spell.defence == "none":
        return None
    answered = (details.get("answers") or {}).get(eid)  # a player's pick (issue #418)
    if answered is not None:
        return None if answered == "take" else answered
    if i == 0 and not spell.area:
        pick = getattr(action, "defence", "take")
        return None if pick == "take" or pick.startswith("counter:") else pick
    dodging = action.params.get("dodging") or []
    return "dodge" if isinstance(dodging, list) and eid in dodging else None


def _defend(
    rules: D20,
    fight: JSON,
    changes: _Changes,
    eid: str,
    pick: str,
    dragon: bool,
    dice: Dice,
    npc: bool = True,
) -> tuple[JSON, tuple[int, int, bool] | None]:
    """A dodge or shield parry against a spell, using the defender's card. Against a natural
    1 only a natural 1 stops it."""
    char, name = changes[eid], changes.name(eid)
    if (
        hazards.cannot_act(char)
        or eid not in fight.get("cards", {})
        or any(eid in fight.get(key, []) for key in ("acted", "reacted"))
    ):
        return fight, None
    how, _, item = pick.partition(":")
    how = how.partition("+")[0]
    weapon = rules.pack.weapons.get(item) if how == "parry" else None
    if how == "parry" and (weapon is None or item != char.get("shield")):
        return fight, None
    rolled = rules._defend(how, char, name, dice, weapon, npc=npc, found=changes.found, by=eid)
    if rolled is None:
        return fight, None
    fight = fights.use_card(fight, eid) or {**fight, "reacted": [*fight.get("reacted", []), eid]}
    stopped = rolled.success and (not dragon or rolled.natural == 1)
    return fight, (rolled.kept, rolled.target, stopped)


def _damage(
    rules: D20,
    spell: Spell,
    changes: _Changes,
    eid: str,
    raw: int,
    row: JSON,
    harm: list[JSON],
    pc: bool,
) -> None:
    char = changes[eid]
    armor = 0
    if not spell.ignore_armor:
        worn = char
        if spell.ignore_metal:  # as if the metal pieces weren't worn
            worn = {**char, **{slot: None for _, slot, a in rules._worn_armor(char) if a.metal}}
        armor = rules._armor(worn, spell.damage_type)
    damage = rules._resisted(char, spell.damage_type, max(0, raw - armor), magic=True)
    row.update(raw=raw, armor=armor, damage=damage, hp_before=char.get("hp"))
    if damage and isinstance(char.get("hp"), int):
        rules._hurt(changes, eid, damage, pc, True, harm)


def _after_hit(
    rules: D20,
    spell: Spell,
    changes: _Changes,
    caster: str,
    eid: str,
    power: int,
    dice: Dice,
    row: JSON,
) -> None:
    """What a damage spell does besides HP (issue #419): WP lost, left cold until warm, and
    humanoids frozen in place."""
    char, name = changes[eid], changes.name(eid)
    if char.get("dead"):
        return
    if spell.wp_dice:
        lost = sum(dice.roll(*spell.wp_dice, label=f"{spell.name} WP on {name}", by=caster))
        changes.set(eid, "wp", max(0, char.get("wp", 0) - lost))
        row["wp_lost"] = lost
    if spell.chill:  # cold: no healing until warm again, which the GM's cold call ends
        changes.set(eid, "cold", {"next": None, **(char.get("cold") or {}), "failed": True})
        row["chilled"] = True
    if spell.freeze and char.get("creature", "humanoid") == "humanoid":
        frozen = {
            "spell": spell.name,
            "effect": "hold",
            "power": power,
            "caster": caster,
            "until": None if spell.duration == "instant" else lasting.until(spell, changes.clock),
            "skill": spell.skill,
            "escape": "turn",  # a free roll each turn: frozen, they can't act at all
            "frozen": True,
        }
        kept = [e for e in lasting.entries(char) if e["spell"] != spell.name]
        changes.set(eid, lasting.LASTING, [*kept, frozen])
        row["frozen"] = True


def _heal(
    rules: D20,
    spell: Spell,
    changes: _Changes,
    eid: str,
    count: int,
    sides: int,
    dice: Dice,
    by: str | None = None,
) -> JSON:
    char = changes[eid]
    if char.get("dead"):
        return {"note": f"{changes.name(eid)} is dead"}
    raw = sum(dice.roll(count, sides, label=f"{spell.name} heals", by=by)) if count else 0
    hp, most = char.get("hp", 0), char.get("max_hp", char.get("hp", 0))
    healed = max(0, min(most, hp + raw) - hp)
    out: JSON = {"raw": raw, "healed": healed}
    if char.get("bleeding"):  # healing magic stops a bleeding wound (D-140)
        changes.set(eid, "bleeding", None)
        out["stanched"] = True
    if healed:
        changes.set(eid, "hp", hp + healed)
        if char.get("death") is not None:  # back on their feet: no more death rolls
            changes.set(eid, "death", None)
    if spell.injuries:
        injuries = list(char.get("injuries") or [])
        fits = [
            j
            for j in injuries
            if spell.injuries == "any" or j.get("days") is not None or j.get("until") is not None
        ]
        if fits:
            injuries.remove(fits[0])
            changes.set(eid, "injuries", injuries)
            out["injury"] = fits[0].get("text", "an injury")
    return out


def _level_dice(spell: Spell, level: int) -> tuple[int, int]:
    """The pack's dice for a power level, from its ``level_dice`` table (#458)."""
    return spell.level_dice[min(max(level, 1), len(spell.level_dice)) - 1]


def _transfer(
    changes: _Changes, action: Action, eid: str, count: int, sides: int, dice: Dice
) -> JSON:
    """Move WP between the caster and the target: ``give`` (the default) or ``take``, up to
    what the giver has and the taker can hold."""
    take = action.params.get("direction") == "take"
    giver, taker = (eid, action.actor) if take else (action.actor, eid)
    rolled = sum(dice.roll(count, sides, label="WP moved", by=action.actor)) if count else 0
    have = changes[giver].get("wp", 0)
    room = changes[taker].get("max_wp", 0) - changes[taker].get("wp", 0)
    moved = max(0, min(rolled, have, room))
    if moved:
        changes.set(giver, "wp", have - moved)
        changes.set(taker, "wp", changes[taker].get("wp", 0) + moved)
    return {"moved": moved, "from": changes.name(giver), "to": changes.name(taker)}


def _chain(
    rules: D20,
    spell: Spell,
    changes: _Changes,
    fight: JSON,
    aimed: list[str],
    power: int,
    harm: list[JSON],
    party: set[str],
    dice: Dice,
    by: str | None = None,
) -> list[JSON]:
    """The spell jumps on to random foes near the last one hit, each step its own dice."""
    rows: list[JSON] = []
    hit = list(aimed)
    last = aimed[0]
    for count, sides in spell.chain:
        near = [
            e
            for e in fight.get("cards", {})
            if e not in hit
            and e not in party
            and not changes[e].get("dead")
            and changes[e].get("hp", 0) > 0
            and abs(fights.distance(fight, e) - fights.distance(fight, last)) <= CHAIN_METERS
        ]
        if not near:
            break
        (n,) = dice.roll(1, len(near), label=f"{spell.name} jumps")
        eid = near[n - 1]
        hit.append(eid)
        last = eid
        row: JSON = {"id": eid, "name": changes.name(eid), "chain": True}
        rows.append(row)
        if why := _no_effect(spell, changes[eid]):
            row["note"] = f"{spell.name} {why}"
            continue
        raw = sum(
            dice.roll(count + power - 1, sides, label=f"{spell.name} on {row['name']}", by=by)
        )
        _damage(rules, spell, changes, eid, raw, row, harm, eid in party)
    return rows


def double(rules: D20, state: JSON, resolution: Resolution) -> Resolution:
    """A natural 1's pick: the spell's damage or healing counts twice (D-101)."""
    from aigm_d20 import _applied, _Changes

    details = dict(resolution.details)
    rows = details.get("spell_rows") or []
    if not rows:
        return resolution
    changes = _Changes(_applied(state, resolution.deltas))
    spell = rules.pack.spells[details["spell"]["name"]]
    harm: list[JSON] = []
    party = set(state.get("party") or [])
    out = []
    for row in rows:
        row = dict(row)
        if row.get("raw") and "damage" in row:
            extra = rules._resisted(changes[row["id"]], spell.damage_type, row["raw"], magic=True)
            rules._hurt(changes, row["id"], extra, row["id"] in party, True, harm)
            row["damage"] += extra
        elif row.get("raw") and "healed" in row:
            char = changes[row["id"]]
            more = max(0, min(char.get("max_hp", 0), char.get("hp", 0) + row["raw"]) - char["hp"])
            if more:
                changes.set(row["id"], "hp", char["hp"] + more)
                row["healed"] += more
        out.append(row)
    details["spell_rows"] = out
    if harm:
        details["harm"] = [*details.get("harm", []), *harm]
    return Resolution(
        resolution.success, resolution.summary, [*resolution.deltas, *changes.deltas], details
    )


def brief_lines(details: JSON) -> list[str]:
    """What the narrator hears about each target."""
    lines = []
    for row in details.get("spell_rows") or []:
        who = row["name"]
        jump = " as the spell jumps on" if row.get("chain") else ""
        if row.get("note"):
            lines.append(f"{who}: {row['note']}.")
        elif row.get("defended"):
            lines.append(f"{who} gets out of the way with a {row['defence']['how']}: no harm.")
        elif "healed" in row:
            line = f"{who} is healed by {row['healed']} HP"
            if row.get("injury"):
                line += f" and recovers from {row['injury']}"
            lines.append(line + ".")
        elif said := arcana.brief_lines(row):
            lines += said
        elif "moved" in row:
            lines.append(f"{row['moved']} WP pass from {row['from']} to {row['to']}.")
        elif said := lasting.brief_lines(row):
            lines += said
        elif row.get("test") and "damage" not in row:
            lines.append(f"{who} keeps their footing ({row['test']['skill']}).")
        elif "damage" in row:
            pushed = f", thrown {row['meters']} m" if "meters" in row else ""
            prone = " and left prone" if row.get("prone") else ""
            lines.append(f"{who} is hit{jump}{pushed}{prone}: {row['size']}.")
            if row.get("wp_lost"):
                lines.append(f"{who} feels their will drain away.")
            if row.get("chilled"):
                lines.append(f"{who} is chilled to the bone and can't heal until warm again.")
            if row.get("frozen"):
                lines.append(f"{who} is frozen in place and can't act until breaking free.")
    return lines

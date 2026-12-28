"""Experience: marks, the end of a session and advancement rolls (issue #366, D-099),
teachers and new heroic abilities (issue #367, D-100).

A dragon or demon on a skill roll marks that skill. At the end of a session (the player
presses End session after the pack's least number of turns), code answers the questions it
can check from its own records and the AI as GM judges the rest; each yes is a mark on a
skill the player picks (the GM picks for companions). Then code rolls a D20 per marked
skill: above the level, the skill goes up one, to the pack's cap. Kept on the sheet, by code
only: ``marks``, ``session``, ``visited``, ``memento_used`` and ``weakness_gone``.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from aigm.core.names import entity_title
from aigm.dice import Dice
from aigm.ruleset import JSON, Action, Button, Choice, IntentError, Pick, Resolution, StateDelta

if TYPE_CHECKING:
    from aigm_d20 import D20, _Changes

FIELDS = ("marks", "session", "visited", "memento_used", "weakness_gone", "taught", "deed")
DEED_GAP = 3
"""Sessions between grand deeds while the game has no adventures (rules notes p. 29)."""
QUESTIONS = (
    "took part in the session",
    "explored a new place",
    "defeated a dangerous foe",
    "overcame an obstacle without force",
    "gave in to their weakness",
    "a bond with another player character changed",
)
"""The book's five questions and a sixth, a house rule: a bond between two player
characters moved to another level this session (D-102)."""


@dataclass(frozen=True)
class Experience:
    turns: int
    """Turns a session lasts at least before End session is offered."""
    teacher: int = 0
    """The least skill a teacher needs (and above the student's), or 0 for no teachers."""
    lesson: int = 0
    """What a shift of lessons costs, in the smallest coin."""
    mission_marks: int = 0
    """Solo: a lone hero's marks, on skills the player picks, for a session that ends on a
    finished mission, instead of the questions (D-159). 0 keeps the questions."""


def read(raw: Any) -> Experience | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("experience must be a table")
    numbers = [
        raw.get("turns"),
        raw.get("teacher", 0),
        raw.get("lesson", 0),
        raw.get("mission_marks", 0),
    ]
    if any(type(n) is not int or n < 0 for n in numbers) or numbers[0] < 1:
        raise ValueError(
            "experience.turns, teacher, lesson and mission_marks must be whole numbers"
        )
    return Experience(*numbers)


def _people(state: JSON, actor: str) -> list[str]:
    chars = state["entities"]
    pcs = state.get("party") or [actor]
    return [
        e
        for e, c in chars.items()
        if (e in pcs or c.get("companion") is True) and not c.get("dead") and "skills" in c
    ]


def _session(char: JSON) -> JSON:
    return char.get("session") or {"n": 1, "since": 0}


def session_of(rules: D20, actor: str, state: JSON) -> int | None:
    char = state["entities"].get(actor)
    if rules.pack.experience is None or char is None:
        return None
    return int(_session(char)["n"])


def _bond_changed(state: JSON, eid: str, since: int) -> bool:
    """Whether a bond from or toward this player character moved to another level after
    turn ``since``, by code from the story (``changed``; the player's edits don't count)."""
    for other, char in state["entities"].items():
        for target, bond in (char.get("bonds") or {}).items():
            if eid in (other, target) and isinstance(bond, dict):
                if (bond.get("changed") or 0) > since:
                    return True
    return False


def _marked(char: JSON, deltas: list[StateDelta], eid: str) -> list[str]:
    """The marks on a sheet after earlier deltas in this resolution."""
    marks = list(char.get("marks") or [])
    for d in deltas:
        if d.target == eid and d.path == "marks" and isinstance(d.value, list):
            marks = list(d.value)
    return marks


def on_roll(rules: D20, action: Action, state: JSON, result: Resolution) -> Resolution:
    """After an action: a dragon or demon marks the skill rolled, and the actor's session
    record notes a place they haven't been before."""
    from aigm_d20 import NATURAL_FAILURE, NATURAL_SUCCESS

    if rules.pack.experience is None:
        return result
    eid, chars = action.actor, state["entities"]
    char = chars.get(eid)
    if char is None or eid not in _people(state, eid) or "skills" not in char:
        return result
    deltas = list(result.deltas)
    skill = result.details.get("skill")
    if skill is None and action.kind == "attack":
        weapon = rules._wielded(char) or rules.pack.weapons.get(rules.pack.unarmed or "")
        skill = weapon.skill if weapon else None
    natural = result.details.get("natural")
    if natural in (NATURAL_SUCCESS, NATURAL_FAILURE) and skill in rules.pack.skills:
        marks = _marked(char, deltas, eid)
        if skill not in marks:
            deltas.append(StateDelta("set", eid, "marks", [*marks, skill]))
    place = state.get("scene", {}).get("location")
    if place and place not in (char.get("visited") or []):
        deltas.append(StateDelta("set", eid, "visited", [*(char.get("visited") or []), place]))
        if char.get("visited") is not None:  # the first place seen isn't new
            now = next(  # keep what the roll itself marked this session (D-140)
                (d.value for d in reversed(deltas) if d.target == eid and d.path == "session"),
                _session(char),
            )
            deltas.append(StateDelta("set", eid, "session", {**now, "new_place": True}))
    return result if deltas == result.deltas else replace(result, deltas=deltas)


def track(rules: D20, state: JSON, changes: _Changes) -> list[str]:
    """Each turn: the player's characters present note the place, if they've never been there
    (a freeform turn resolves nothing, so this can't wait for a roll)."""
    place = state.get("scene", {}).get("location")
    if rules.pack.experience is None or not place:
        return []
    chars = state["entities"]
    for eid in state.get("scene", {}).get("present", []):
        char = chars.get(eid) or {}
        ours = eid in state.get("party", []) or char.get("companion") is True
        if "skills" in char and (ours or "visited" in char) and not char.get("dead"):
            seen = char.get("visited")
            if place not in (seen or []):
                changes.set(eid, "visited", [*(seen or []), place])
                if seen is not None:  # the first place seen isn't new
                    changes.set(eid, "session", {**_session(char), "new_place": True})
    return []


def won(rules: D20, changes: _Changes, fight: JSON) -> None:
    """A won fight counts as a dangerous foe defeated, for everyone on the player's side."""
    if rules.pack.experience is None:
        return
    for e in fight.get("fighters", []):
        char = changes[e]
        if (e in fight.get("pcs", []) or char.get("companion") is True) and "skills" in char:
            changes.set(e, "session", {**_session(char), "foe": True})


def goals_since(state: JSON, since: int) -> tuple[bool, bool]:
    """Whether a mission and whether a job was finished after turn ``since`` (D-159).

    Code keeps both: a pack's in-order mission is finished when the party is back where it
    was briefed after reaching the site (``campaign.rumors.finished``), or an adventure
    ended (``campaign.plan.finished``, D-195), a job when code marks it done
    (``done_turn``)."""
    rumors = (state.get("campaign") or {}).get("rumors") or {}
    plan = (state.get("campaign") or {}).get("plan") or {}
    mission = any(t > since for t in (rumors.get("finished") or {}).values()) or any(
        t > since for t in (plan.get("finished") or {}).values()
    )  # an adventure that ended counts as a mission done (D-195)
    job = any(
        e.get("kind") == "job" and e.get("status") == "done" and (e.get("done_turn") or 0) > since
        for e in state["entities"].values()
    )
    return mission, job


def button(rules: D20, actor: str, state: JSON) -> Button | None:
    """End session, offered outside fights once the party finished a goal (D-159): a
    mission at any time, a job once the session has lasted the pack's turns. With no goal
    finished it is offered after twice that, so a game without jobs still advances."""
    rule = rules.pack.experience
    if rule is None or state.get("fight"):
        return None
    char = state["entities"][actor]
    since = _session(char)["since"]
    played = state.get("turn", 0) - since
    mission, job = goals_since(state, since)
    if mission:
        return Button("end_session", "Mission done: End session", intent=True)
    if job and played >= rule.turns:
        return Button("end_session", "Job done: End session", intent=True)
    if played < 2 * rule.turns:
        rumors = (state.get("campaign") or {}).get("rumors") or {}
        goal = "a mission or a job" if rumors.get("in_order") else "a job"
        why = f"A session ends when the party finishes {goal}."
        if played < rule.turns:
            why = f"{why[:-1]}, after {rule.turns} turns ({played} so far)."
        return Button("end_session", "End session", False, why)
    from aigm_d20 import SHIFT

    rested = (char.get("rested") or {}).get("shift")
    good = rested is not None and rested >= state.get("clock", 0) // SHIFT - 1
    label = "Good place to stop: End session" if good else "End session"
    return Button("end_session", label, intent=True)


def action_spec(rules: D20) -> list[JSON]:
    from aigm_d20 import _action_spec

    if rules.pack.experience is None:
        return []
    ids = {"type": "array", "items": {"type": "string"}}
    return [
        _action_spec(
            "end_session",
            "The player ends the session. As GM, judge leniently from the whole story of this "
            "session: who overcame an obstacle without force or violence (obstacle), who "
            "gave in to their weakness (gave_in), and who clearly acted against it (overcame). "
            "For each companion, list the skills that fit what they did, best first.",
            {
                "obstacle": ids,
                "gave_in": ids,
                "overcame": ids,
                "grand_deed": {
                    **ids,
                    "description": "Rarely: who did something truly heroic this session "
                    "and earns a new heroic ability.",
                },
                "memento_lost": {
                    **ids,
                    "description": "Player characters whose memento was lost or destroyed in "
                    "the story; they get a new one.",
                },
                "reason": {"type": "string", "description": "A short reason for each yes."},
                "companion_skills": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "skills": {"type": "array", "items": {"enum": list(rules.pack.skills)}},
                        },
                    },
                },
            },
            "obstacle",
            "gave_in",
            "overcame",
            "reason",
        )
    ]


def end_session(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    """Answer the six questions for everyone; companions' marks are placed now, the
    player characters' wait for the player's picks."""
    from aigm_d20 import _reason

    if rules.pack.experience is None:
        raise IntentError("this rules pack has no experience rules")
    rules._outside_fight(action, state)
    if action.actor not in (state.get("party") or [action.actor]):
        # Nobody is asked to pick on a companion's action, so the heroes' marks would be lost.
        raise IntentError("only one of the heroes can end the session")
    if (why := button(rules, action.actor, state)) is None or not why.enabled:
        raise IntentError(why.reason if why else "the session can't end now")
    params, chars = action.params, state["entities"]
    lists = {}
    for key in ("obstacle", "gave_in", "overcame", "grand_deed", "memento_lost"):
        value = params.get(key, [])
        if not isinstance(value, list):
            raise IntentError(f"{key} must list character IDs")
        lists[key] = set(value)
    reason = _reason(params, "reason")
    wanted = {
        row.get("id"): list(row.get("skills") or [])
        for row in params.get("companion_skills") or []
        if isinstance(row, dict)
    }
    rows, picks, deltas = [], [], []
    pcs = state.get("party") or [action.actor]
    mission, _ = goals_since(state, _session(chars[action.actor])["since"])
    solo_marks = rules.pack.experience.mission_marks if mission and len(pcs) == 1 else 0
    for eid in _people(state, action.actor):
        char, name = chars[eid], entity_title(chars[eid]) or eid
        session, pc = _session(char), not chars[eid].get("companion")
        weakness = pc and bool(char.get("weakness"))
        solo = pc and solo_marks > 0
        answers = [
            True,
            bool(session.get("new_place")),
            bool(session.get("foe")),
            eid in lists["obstacle"],
            weakness and eid in lists["gave_in"] and eid not in lists["overcame"],
            pc and _bond_changed(state, eid, session["since"]),
        ]
        count = sum(answers)
        if solo:  # a lone hero's marks for a finished mission, instead of the questions
            answers, count = [False] * len(QUESTIONS), rules.pack.experience.mission_marks
        mementos = rules.pack.creation.mementos if rules.pack.creation else ()
        if pc and eid in lists["memento_lost"] and mementos:  # a new keepsake (issue #407)
            (draw,) = dice.roll(1, len(mementos), label=f"{name} new memento")
            deltas.append(StateDelta("set", eid, "memento", mementos[draw - 1]))
        if weakness and eid in lists["overcame"]:
            count += 2
            deltas += [
                StateDelta("set", eid, "weakness", None),
                StateDelta("set", eid, "weakness_gone", session["n"]),
            ]
        if pc:  # no more marks than unmarked skills, so the picks can always finish
            count = min(count, sum(k not in (char.get("marks") or []) for k in rules.pack.skills))
        yes = [q for q, a in zip(QUESTIONS, answers, strict=True) if a]
        rows.append({"id": eid, "name": name, "yes": yes, "marks": count})
        if pc:
            picks.append([eid, count])
        else:
            deltas += _companion_marks(rules, eid, char, count, wanted.get(eid, []), dice)
    due = [e for e, _ in picks if new_weakness_due(chars[e])]
    deeds = [
        e
        for e in _people(state, action.actor)
        if e in lists["grand_deed"]
        and _session(chars[e])["n"] - chars[e].get("deed", -DEED_GAP) >= DEED_GAP
    ]
    deltas += [StateDelta("set", e, "deed", _session(chars[e])["n"]) for e in deeds]
    details: JSON = {
        "session_end": {"picks": picks, "rows": rows, "reason": reason, "weakness": due},
        "abilities_due": deeds,
    }
    if not any(n for _, n in picks):
        return _advance(rules, action, state, deltas, details, dice)
    return Resolution(True, "The session ends", deltas, details)


def _companion_marks(
    rules: D20, eid: str, char: JSON, count: int, wanted: list[str], dice: Dice
) -> list[StateDelta]:
    """The GM's skills for a companion, best first; any left are drawn from their best."""
    marks = list(char.get("marks") or [])
    by_level = sorted(char["skills"], key=lambda s: -char["skills"][s])
    pool = [s for s in (*wanted, *by_level) if s in rules.pack.skills]
    for skill in dict.fromkeys(pool):
        if count <= 0:
            break
        if skill not in marks:
            marks.append(skill)
            count -= 1
    return [StateDelta("set", eid, "marks", marks)]


def _pending(details: JSON) -> tuple[str, int] | None:
    for eid, count in (details.get("session_end") or {}).get("picks", []):
        if count:
            return eid, count
    return None


def choices(rules: D20, resolution: Resolution, state: JSON) -> list[Choice]:
    """A pick of an unmarked skill for each mark a player character earned, then a new
    weakness for anyone a full session past overcoming theirs."""
    pending = _pending(resolution.details)
    if pending is None:
        due = (resolution.details.get("session_end") or {}).get("weakness") or []
        if not due:
            return _ability_choice(rules, resolution, state)
        name = entity_title(state["entities"][due[0]]) or due[0]
        ask = "A new weakness, in a few words, ideally from what happened in play."
        return [Choice("weakness", f"Pick a new weakness for {name}", ask=ask, heroes=(due[0],))]
    eid, count = pending
    char = state["entities"][eid]
    marks = _marked(char, resolution.deltas, eid)
    options = tuple((s, s) for s in rules.pack.skills if s not in marks)
    name = entity_title(char) or eid
    word = "mark" if count == 1 else "marks"
    return [
        Choice(
            "mark", f"Mark a skill for {name}", f"{count} {word} to place", options, heroes=(eid,)
        )
    ]


def choose(
    rules: D20, action: Action, resolution: Resolution, pick: Pick, state: JSON, dice: Dice
) -> Resolution:
    offered = choices(rules, resolution, state)
    end = resolution.details.get("session_end") or {}
    if offered and offered[0].id == "ability" and pick.choice == "ability":
        return _grant(rules, resolution, pick, state, offered[0])
    if offered and offered[0].id == "weakness" and pick.choice == "weakness":
        text = " ".join(pick.text.split()[:12])
        if not text:
            raise IntentError("write the new weakness")
        eid, *rest = end["weakness"]
        deltas = [
            *resolution.deltas,
            StateDelta("set", eid, "weakness", text),
            StateDelta("set", eid, "weakness_gone", None),
        ]
        details = {**resolution.details, "session_end": {**end, "weakness": rest}}
        return replace(resolution, deltas=deltas, details=details)
    if not offered or pick.choice != "mark" or pick.option not in dict(offered[0].options):
        raise IntentError("pick an unmarked skill")
    eid, _ = _pending(resolution.details) or ("", 0)
    marks = _marked(state["entities"][eid], resolution.deltas, eid)
    deltas = [*resolution.deltas, StateDelta("set", eid, "marks", [*marks, pick.option])]
    picks = [[e, n - 1 if e == eid else n] for e, n in end["picks"]]
    details = {**resolution.details, "session_end": {**end, "picks": picks}}
    if _pending(details) is not None:
        return Resolution(True, resolution.summary, deltas, details)
    return _advance(rules, action, state, deltas, details, dice)


def decline(
    rules: D20, action: Action, resolution: Resolution, state: JSON, dice: Dice
) -> Resolution | None:
    """Go on without what is offered now; ``None`` when nothing is. The others still get
    theirs (D-410)."""
    offered = choices(rules, resolution, state)
    if not offered:
        return None
    details, (eid,) = dict(resolution.details), offered[0].heroes
    if offered[0].id == "ability":
        details["abilities_due"] = [e for e in details["abilities_due"] if e != eid]
        return replace(resolution, details=details)
    end = details["session_end"]
    if offered[0].id == "weakness":
        details["session_end"] = {**end, "weakness": end["weakness"][1:]}
        return replace(resolution, details=details)
    picks = [[e, 0 if e == eid else n] for e, n in end["picks"]]
    details["session_end"] = {**end, "picks": picks}
    if _pending(details) is not None:
        return replace(resolution, details=details)
    return _advance(rules, action, state, list(resolution.deltas), details, dice)


def _advance(
    rules: D20,
    action: Action,
    state: JSON,
    deltas: list[StateDelta],
    details: JSON,
    dice: Dice,
) -> Resolution:
    """A D20 per marked skill: above the level, one up to the cap. Marks clear and a new
    session begins."""
    cap, chars, lines, rolls = rules.pack.max_attribute, state["entities"], [], []
    turn = state.get("turn", 0)
    for eid in _people(state, action.actor):
        char, name = chars[eid], entity_title(chars[eid]) or eid
        skills = dict(char["skills"])
        for skill in _marked(char, deltas, eid):
            level = skills.get(skill, 0)
            (roll,) = dice.roll(1, 20, label=f"{name} {skill} advancement", by=eid)
            up = roll > level and level < cap
            if up:
                skills[skill] = level + 1
                if (char.get("taught") or {}).get(skill):  # a teacher may help again
                    taught = {k: v for k, v in char["taught"].items() if k != skill}
                    deltas.append(StateDelta("set", eid, "taught", taught))
                if level + 1 == cap and eid not in details.get("abilities_due", []):
                    details = {**details, "abilities_due": [*details.get("abilities_due", []), eid]}
            rolls.append({"name": name, "skill": skill, "roll": roll, "up": up})
            lines.append(f"{name}'s {skill} {'improves' if up else 'stays'}")
        if skills != char["skills"]:
            deltas.append(StateDelta("set", eid, "skills", skills))
        deltas.append(StateDelta("set", eid, "marks", []))
        session = _session(char)
        deltas.append(StateDelta("set", eid, "session", {"n": session["n"] + 1, "since": turn}))
    end = {**details["session_end"], "rolls": rolls}
    slip = [
        [r["name"], f"{r['skill']}: {r['roll']}, {'+1' if r['up'] else 'no change'}"] for r in rolls
    ]
    summary = ". ".join(["The session ends", *lines])
    return Resolution(True, summary, deltas, {**details, "session_end": end, "slip": slip})


def brief(details: JSON) -> list[str]:
    end = details.get("session_end")
    if not end:
        return []
    lines = ["The session is over. Close this part of the story at a calm moment"]
    for row in end["rows"]:
        lines.append(f"{row['name']}: {', '.join(row['yes'])}")
    return lines


def memento(rules: D20, char: JSON) -> bool:
    """Whether a player character's memento can heal an extra condition this session."""
    if rules.pack.experience is None or not char.get("memento") or char.get("companion"):
        return False
    return char.get("memento_used") != _session(char)["n"]


def memento_used(char: JSON) -> int:
    return _session(char)["n"]


def this_session(char: JSON) -> JSON:
    """The character's record of the session being played; a new session starts it afresh."""
    return dict(_session(char))


def new_weakness_due(char: JSON) -> bool:
    """A full session without a weakness after overcoming one: time to pick a new one."""
    gone = char.get("weakness_gone")
    return gone is not None and not char.get("weakness") and _session(char)["n"] > gone


def eligible(rules: D20, char: JSON, skills: dict[str, int] | None = None) -> list[str]:
    """Heroic abilities a character may take: not a kin's, requirements met, not held
    (unless it may be held more than once)."""
    from aigm_d20 import abilities

    skills = skills if skills is not None else char.get("skills") or {}
    have = set(char.get("abilities") or [])
    return [
        name
        for name, a in rules.pack.abilities.items()
        if not a.kin
        and (name not in have or a.effect in abilities.REPEATABLE)
        and (not a.requires or any(skills.get(r, 0) >= a.level for r in a.requires))
    ]


def _ability_choice(rules: D20, resolution: Resolution, state: JSON) -> list[Choice]:
    """A new heroic ability for the first character who earned one."""
    for eid in resolution.details.get("abilities_due") or []:
        char = _sheet_after(state["entities"][eid], resolution.deltas, eid)
        options = tuple((n, n) for n in eligible(rules, char))
        if options:
            name = entity_title(char) or eid
            return [
                Choice(
                    "ability",
                    f"Pick a new heroic ability for {name}",
                    options=options,
                    heroes=(eid,),
                )
            ]
    return []


def _sheet_after(char: JSON, deltas: list[StateDelta], eid: str) -> JSON:
    out = dict(char)
    for d in deltas:
        if d.target == eid and d.op == "set" and "." not in d.path:
            out[d.path] = d.value
    return out


def _grant(
    rules: D20, resolution: Resolution, pick: Pick, state: JSON, offered: Choice
) -> Resolution:
    from aigm_d20 import abilities

    if pick.option not in dict(offered.options):
        raise IntentError("pick one of the abilities offered")
    due = list(resolution.details["abilities_due"])
    eid = next(
        e for e in due if eligible(rules, _sheet_after(state["entities"][e], resolution.deltas, e))
    )
    char = _sheet_after(state["entities"][eid], resolution.deltas, eid)
    after = abilities.grant(rules.pack.abilities, char, [pick.option])
    deltas = [
        *resolution.deltas,
        *(StateDelta("set", eid, k, v) for k, v in after.items() if char.get(k) != v),
    ]
    due.remove(eid)
    name = entity_title(char) or eid
    summary = f"{resolution.summary}. {name} gains {pick.option}"
    return replace(
        resolution,
        summary=summary,
        deltas=deltas,
        details={**resolution.details, "abilities_due": due},
    )


def train_spec(rules: D20) -> list[JSON]:
    from aigm_d20 import _action_spec

    rule = rules.pack.experience
    if rule is None or not rule.teacher:
        return []
    return [
        _action_spec(
            "train",
            "Outside a fight, the actor spends a shift being taught a skill by someone present "
            "who has agreed to teach them. Set free when the teacher asks nothing for it.",
            {
                "teacher": {"type": "string"},
                "skill": {"enum": list(rules.pack.skills)},
                "free": {"type": "boolean"},
            },
            "teacher",
            "skill",
        )
    ]


def train(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    """A shift with a teacher: an extra advancement roll at once, once per teacher until the
    skill improves by experience."""
    from aigm import coins
    from aigm_d20 import SHIFT, _Changes

    rule = rules.pack.experience
    if rule is None or not rule.teacher:
        raise IntentError("this rules pack has no teachers")
    rules._outside_fight(action, state)
    params, changes = action.params, _Changes(state)
    who = rules._present(state, params.get("teacher"), "teacher", (action.actor,))
    skill = params.get("skill")
    if skill not in rules.pack.skills:
        raise IntentError("name the skill to learn")
    char, name, teacher = changes[action.actor], changes.name(action.actor), changes.name(who)
    level = char["skills"].get(skill, 0)
    _, theirs = rules._target(changes[who], skill, teacher, npc=True)
    if theirs < rule.teacher or theirs <= level:
        return Resolution(False, f"{teacher} doesn't know {skill} well enough to teach {name}")
    if who in (char.get("taught") or {}).get(skill, []):
        why = f"{name} has learned all {teacher} can teach of {skill} until they improve by use"
        return Resolution(False, why)
    if rule.lesson and not params.get("free") and rules.pack.money:
        mine = coins.purse(char, rules.pack.money)
        if not coins.pay_worth(mine, rule.lesson, rules.pack.money):
            return Resolution(False, f"{name} can't pay {teacher} for the lessons")
        changes.set(action.actor, coins.COINS, mine)
    (roll,) = dice.roll(1, 20, label=f"{name} {skill} lesson", by=action.actor)
    details: JSON = {"slip": [[name, f"{skill} lesson: {roll} against {level}"]]}
    up = roll > level and level < rules.pack.max_attribute
    if up:
        changes.set(action.actor, "skills", {**char["skills"], skill: level + 1})
        taught = dict(char.get("taught") or {})
        taught[skill] = [*taught.get(skill, []), who]
        changes.set(action.actor, "taught", taught)
        if level + 1 == rules.pack.max_attribute:
            details["abilities_due"] = [action.actor]
    details.update(rules._elapse(state, changes, SHIFT, dice, action.actor))
    word = "improves" if up else "doesn't improve this time"
    return Resolution(
        True,
        f"{name} spends a shift learning {skill} from {teacher} and {word}",
        changes.deltas,
        details,
    )


def join_late(rules: D20, sheet: JSON, state: JSON, dice: Dice) -> tuple[JSON, list[str]]:
    """A new player character joining after the party fell (D-055, issue #406): one extra
    advancement roll per session the campaign has played, on the profession's skills in
    turn, and heroic abilities up to the most any earlier player character had."""
    chars = state["entities"]
    earlier = [chars[e] for e in state.get("party") or [] if e in chars]
    played = max((_session(c)["n"] for c in earlier), default=1) - 1
    name, cap = entity_title(sheet) or "The new character", rules.pack.max_attribute
    skills, lines = dict(sheet["skills"]), []
    creation = rules.pack.creation
    profession = creation.professions.get(sheet.get("profession", "")) if creation else None
    order = [s for s in (profession.skills if profession else ()) if s in skills] or sorted(skills)
    for n in range(played):
        skill = order[n % len(order)]
        level = skills[skill]
        (roll,) = dice.roll(1, 20, label=f"{name} {skill} advancement")
        up = roll > level and level < cap
        if up:
            skills[skill] = level + 1
        lines.append(f"{name}'s {skill} {'improves' if up else 'stays'}")
    abilities = list(sheet.get("abilities") or [])

    def heroic(held: object) -> int:
        table = rules.pack.abilities
        names = held if isinstance(held, list) else []
        return sum(1 for a in names if a in table and not table[a].kin)

    want = max((heroic(c.get("abilities")) for c in earlier), default=0)
    while heroic(abilities) < want:
        options = eligible(rules, {**sheet, "abilities": abilities}, skills)
        if not options:
            break
        (pick,) = dice.roll(1, len(options), label=f"{name} heroic ability")
        abilities.append(options[pick - 1])
        lines.append(f"{name} gains {options[pick - 1]}")
    out = {**sheet, "skills": skills, "abilities": abilities}
    out["session"] = {"n": played + 1, "since": state.get("turn", 0)}
    return out, lines

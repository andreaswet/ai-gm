# D-204 · Named parts of the day and a time tracker

**Date:** 2026-12-19

**Amends:** D-039 and D-057 ("the play page shows ... such as "Day 1, shift 2"").

**Decision:**
- **A ruleset may name a clock unit's counts.** `ClockUnit` has an optional `names`, one per count of that unit inside the next larger one. The largest unit never has names, because it counts up for ever. Core only reads the names; it never knows what they are (golden rule 2).
- **A named unit shows its name, not a number,** everywhere the clock is read: the play page, appointments, and the narrator and extractor prompts. The extractor is also told the names in order, so "tonight" or "tomorrow morning" can become an amount of time.
- **d20 names its shifts morning, afternoon, evening and night,** in that order, so a game starts on the morning of day 1. The game time reads "Day 3, evening". The rules are unchanged: a day is still four shifts, and rules text still says "a shift" for the length of time.
- **The time tracker** is a row of small marks before the words, one per part of the day, filled up to and including the current one (evening = 3 of 4 filled). It needs only the count and the number of parts, so no template knows which part is night: no sun or moon icon. It stays where the time already was (left-page runner, story runner, phone place line), quiet and not a control. The marks are hidden from screen readers; the words carry the time. A clock without names (d20_dr's hours) shows no marks, and a ruleset without a clock shows nothing.
- **The time shows once per screen width.** Place and time in the runners are joined with " · ", and the story's runner hides while the left page shows its own.

**Why:** The human found "shift 3" hard to picture, and asked for morning, afternoon, evening and night and a tracker for the day and the time of day. Naming the counts in the ruleset keeps the engine rules-agnostic and keeps one name for each time everywhere.

**Status:** accepted

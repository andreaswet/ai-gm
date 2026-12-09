# D-091 · Named people get a profession and a few skills

**Date:** 2026-12-09

**Builds on:** D-068 (people sheets), D-072 (no random NPC table).

**Decision:**
- When the sheet for a newly named person is written, the AI also picks their profession and two to four skills they are clearly good at, from the rules pack's lists, to fit the person, the story and the setting. It may add one ability of that profession, and for a magic user a school and spells. Nothing is rolled on the book's NPC table.
- Code checks every pick against the pack and sets the numbers: each picked skill gets the pack's `[people] skill_level`. A bad pick is dropped and the sheet is kept. What the record already has (such as a foe sheet's skills) stays.
- The person's own skills are used when they roll; other skills fall back to the pack's NPC chance as before.
- Spells are kept on the record but do nothing until magic is built (#331). Abilities follow group 8.

**Why:** Andreas, 2026-12-09: NPCs need a kin, a profession and a few setting-specific skills, and magic users need their magic. The AI chooses rather than a table, by D-072.

**Status:** accepted

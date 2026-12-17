# D-186 · Tables the GM asks for, and treasure cards from a roll

**Date:** 2026-12-17

**Amends:** D-167 (named tables) and D-134 (treasure cards).

**Decision:**
- **Asked tables.** A setting pack may list `[[asks]]`: a `region`, one of the pack's named `table`s, `ask` (when the GM should ask for it, at most 30 words) and `on_success`. While the party is in that region, the intent model may name the table in a `table` field. Code rolls it with the turn's dice and tells the narrator the result, which the narrator keeps. A table with `on_success = true` is rolled only when the turn's action succeeded, so a failed search finds nothing.
- **Treasure from a row.** A table row may say `treasure = N` (0 to 6). When it comes up, code draws that many cards from the rules pack's deck and lays them at the party's place, as for a place's treasure on first entry, and a trap among them springs that turn. Only asked tables may hold such rows: a pack whose encounter or new-place tables could reach one is refused.

**Why:** The solo booklet's search, scavenge and trap tables decide what a hero finds. Left to the AI, loot and traps came only when it felt like it, and a treasure card was whatever the narrator named (golden rules 1 and 7). A field the GM fills, as for new places, is the smallest way to let code roll the book's tables at the moment the story needs them. Rules out: a table per skill wired into the ruleset, and loot named only in narration.

**Status:** accepted

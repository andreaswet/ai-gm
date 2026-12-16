# D-167 · Packs roll their own tables for new places and encounters

**Date:** 2026-12-16

**Amends:** D-128 (encounter tables) and D-072 (adventure-site tables, for packs that bring their own).

**Decision:**
- **Named tables.** A setting pack may declare `[[tables]]`. A row or a whole table may lead on to other tables (`then`), and a table may be rolled one to `times` times. Code checks the links when the pack loads and refuses loops.
- **Book rows and added rows stay apart.** A table's `rows` are the book's; `added` holds new rows written later. Both are rolled together; the split only shows where each came from, so tables can grow over time.
- **New places.** `[[new_places]]` gives a region a table for a place nobody has described yet. While the party is in that region, the GM may ask for one in its intent answer when it brings the party somewhere new. Code rolls the table, unless the action's roll failed, and the narrator writes the place from the roll, adding its own details but keeping what was rolled. The extractor saves the place as any other (golden rule 7).
- **Always-used encounter tables.** An `[[encounters]]` entry may name a shared table instead of its own rows, and may set `always = true`: an encounter rolled there always comes from the table, never made up. Without it, D-128's one chance in two stands.
- **No canon lock.** Rolls seed what the GM invents; they don't stop it inventing. The GM still names people and places and adds detail, and the story stays open (Andreas wants a sandbox).
- Tables stay in the private pack (golden rule 5); every roll goes through seeded dice (golden rule 3).

**Why:** In a solo adventure the book's tables stand in for the game master. Andreas chose to have code roll them (2026-12-16), so the GM writes from a rolled result instead of picking the obvious option, and asked that tables can grow with fresh ideas. Rules out: rolling tables for plots or people (D-072 stands for those) and the solo book's other tables (search, scavenge, traps, fortune chart) for now.

**Status:** accepted

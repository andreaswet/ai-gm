# D-206 · Book odds for random encounters

**Date:** 2026-12-21

**Supersedes:** D-119 (one chance in twelve) and D-128 (a coin flip between the table and a made-up encounter), for how often encounters happen and where they come from.

**Decision:**
- **The rules pack can widen the encounter die.** Beside `encounter` (die sides), the pack's `[journey]` may give `encounter_on`: an encounter happens when the die shows that or lower (default 1). Code still rolls once each shift of travel and once for the camp on each shift rest in the `wild`.
- **The Dragonbane pack uses the book's odds:** a d12 with `encounter_on = 6`, so something turns up one time in two, as in the adventure book's tables (1 to 6: nothing happens).
- **A region's table always gives the encounter.** The Misty Vale pack marks each region's table `always = true`, so the book table is rolled every time, as the book does. A region without a table still gets one the GM makes up.
- **No book encounter twice.** Code records each table row it uses on the campaign record, by its text, and leaves it out of later rolls, also in other regions that share or repeat the row. Rows a row leads on to (`then`) may come up again. When a region's table has no rows left, the GM makes one up.
- **Unchanged:** tables live only in the private pack (golden rule 5); code rolls them with seeded dice (golden rule 3); the GM may still bring someone in when the story calls for it (D-033).

**Why:** At one chance in twelve, with half of those made up, a typical trip from Outskirt met a book encounter about one time in eight. Andreas chose the book's odds (2026-12-21), so a trip of three rolls now meets something about nine times in ten. With encounters that common, he asked that the same book encounter never happen twice (2026-12-21).

**Status:** accepted

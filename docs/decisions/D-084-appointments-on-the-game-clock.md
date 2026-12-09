# D-084 · Things set for a later time are kept on the game clock

**Date:** 2026-12-09

**Decision:**
- **Setting one.** The extractor reports `appointments` when the story sets something for later (a fair in 3 days, a ship at dawn, a ransom deadline): `what` (at most 15 words), an optional `where` (place ID) and `who` (character IDs), `when` as an amount of one of the ruleset's clock units from now, and `quote`, the words in the narration that set it. Only the GM side sets one (D-077): the quote must be in the narration. A made-up deadline someone states still counts.
- **Kept by code.** Code turns `when` into a clock time (D-039, D-057) and keeps the appointment as an entity of kind `appointment`, which only code writes. A row with no usable time, or in a game with no clock, is dropped with a reason. At most 8 are open at once.
- **What the narrator sees.** The brief lists open appointments due within one of the ruleset's largest clock unit (`SOON`; a day in d20), and, once, those whose time has passed. Code then marks those missed. The extractor may close one as `done` or `called off` with a reason.
- **Later.** Promise due dates (D-079) can use the same `when` shape.

**Why:** The clock existed but nothing was pinned to it, so a date said in the story was forgotten (issue 307). Keeping the time in code follows golden rule 7.

**Status:** accepted

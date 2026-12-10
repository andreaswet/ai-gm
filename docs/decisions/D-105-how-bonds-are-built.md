# D-105 · How bonds between PCs are built

**Date:** 2026-12-10

**Amends:** D-102 (how its parts work in code; the rules themselves stand).

**Decision:**
- **When the extractor gets the bond-act field.** Code adds `bond_acts` and its prompt part only when two player characters share the scene and the player's words name one who isn't acting (by first name or ID). On every other turn the extractor's schema and prompt are unchanged, so a solo turn costs the same.
- **Bond scenes.** On a turn where two PCs with a bond share the scene, no fight is on and the party has had no bond scene this session, code rolls a hidden D6. On a 1, the narrator brief asks the GM to set up a moment that tests one of the bonds, and code records the session number on each PC. The GM picks the bond and the moment. Only a ruleset that counts sessions (the optional `Sessions` protocol; d20 with experience rules) gets bond scenes.
- **Player edits.** The sheet sets a bond's level (the middle of that step) and its line. Before the first turn this changes the start. After it, the edit is saved as a turn of its own with no model call, so undo and replay keep it.
- **The session-end mark.** The sixth question is answered by code: yes for each PC with a bond from or toward them that code moved to another level this session. The player's own edits don't count.
- **AI suggestion.** "Suggest a line" asks the intent model for one line (cut to 25 words) and saves it; the player can edit it.

**Why:** Keeps D-102's promise that bonds cost nothing unless two PCs are together and act toward each other, without an extra model call to find out. Code picking *when* a bond scene comes keeps the once-a-session limit in code (golden rule 7); the GM still chooses *what* it is.

**Status:** accepted

# D-142 · Legendary items only where a setting places them

**Date:** 2026-12-16

**Amends:** D-134 (the treasure deck), D-138 (treasure placed by hand), D-140 (legendary cards). Issue #623.

**Decision:**
- **Legendary items leave the random deck.** A special card may say `deck = false`. Code never draws it at random. The private pack marks its legendary cards this way (Andreas chose "Hand-placed only" after the gear playtest of 16 December 2026, where about 1 card in 4 was legendary).
- **A setting places a card by its ID.** A place's `specials` may hold `{ card = "<id>" }`. The first time the party is there, code lays that card as a find with every power the card fixes, its name and history, stacked powers (`more`) included. A written-out special (D-138) still works as before.
- **Once a game.** A placed card counts as drawn: it is not laid a second time, and it is kept out of the draw on the turn it is laid. A card ID the rules pack has no special card for (or one whose item comes from a table) stops the campaign from being created, with a message naming the place and the card.

**Why:** In the book legendary items are rare, story-placed treasures. At 1 card in 4 they stopped feeling special. A setting already places set-piece treasures by hand (D-138); naming the pack's own card keeps all its powers in pack data and code, with nothing for the AI to decide.
**Status:** accepted

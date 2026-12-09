# D-087 · Items left at a place stay there, and lent items keep their owner

**Date:** 2026-12-09

**Amends:** D-055 (a dropped item no longer leaves the game).

**Decision:**
- **Places hold items.** A place gets an `items` map like a character's, written only by code. A `dropped` item goes to the place the player is in. A new change, `picked up`, moves it from that place to a character present; code refuses it when the item isn't there.
- **Lending.** A `lent` item moves to the borrower, who also gets a code-only `borrowed` row with the item, the count and the `owner`. `returned` gives it back to the owner, who must be present, and clears the row. Code refuses to return more than was borrowed.
- **What the narrator sees.** The brief lists the items lying at the current place, and every loan whose borrower or owner is in the scene.

**Why:** A sword left in a crypt or a key hidden under a stone vanished from the game, and a lent horse was recorded as a gift (issue 309). Keeping both in code follows golden rule 7.

**Status:** accepted

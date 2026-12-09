# D-088 · People keep believing the player's lies until they find out

**Date:** 2026-12-09

**Decision:**
- The extractor reports `lied_to` when the player tells a present character something about themselves or events that the narration shows isn't true, such as a false name: the character's `id` and the `claim` as they now believe it, in at most 15 words.
- Code keeps it on that person's `believes` list, which only code writes: at most 5 claims, oldest dropped, each with its turn. It is listed only under that person in People here (D-070), so they act on it, and it is hidden from the browser.
- When the person finds out (the act "lie or theft found out", D-067, including a broken promise under D-079), code clears their whole list: once caught, they stop believing the player's other stories too.
- An NPC lying to the player stays in their hidden notes and promise intent (D-079).

**Why:** A guard told a false name later used the real one, because the lie wasn't saved (issue 310). Keeping it in code follows golden rule 7.

**Status:** accepted

# D-055 · d20 character creation, inventory, and a dead player character

**Date:** 2026-12-08

**Builds on:** D-036, D-053. Changes the "all PCs dead ends the campaign" rule (D-036, PR #162) once creation exists.

**Decision:**
- **Creation screen, one step per screen.** The steps, in order: kin, profession, age, name, attributes, derived ratings, trained skills, heroic ability, weakness, gear, memento, appearance. Each step can be filled by hand or by "roll the rest for me", and an unfinished character is kept as a draft.
- **Attributes use the book's method only.** Four D6, drop the lowest, placed in order as rolled. The player may swap two results once, then age changes apply. Dice go through `aigm.dice.Dice` (golden rule 3). No point buy or other methods.
- **Optional rules included:** weakness, an alternative heroic ability, a memento, and overcoming a weakness.
- **Inventory is kept by code.** Code holds every item. A model may propose a change; code checks and applies it (golden rule 7). Code tracks weapons at hand (three), armor, helmet and shield (D-053), tiny items, coins with conversion between them, and encumbrance.
- **A dead player character.** The player may take over a surviving companion, or make a new PC who joins with catch-up advancement and heroic abilities. The game ends only when the player stops. Until creation exists, the current rule (all PCs dead ends the campaign) stays.
- **No mages in the first playable version.** Mage professions and magic come right after it.

**Why:** Andreas, 2026-12-08, from the full rulebook review. One step per screen keeps each choice small for a new player; drafts and "roll the rest" let them stop or hurry. Keeping items in code stops the narrator from inventing or losing gear. Letting play continue after a death matches how the game is meant to be played at a table. Leaving magic out keeps the first playable version small (golden rule 8).

**Status:** accepted (2026-12-09, issue #223). The steps and their lists come from the rules pack's `[creation]` table; the screen follows in the web page.

**Built (issue #406):** when every PC is dead, the play page offers "Play on as" each living companion in the scene, and "Make a new character" on the creator page. Either is one recorded turn that sets the party to the new PC (the `@party` delta, written only by the session) and ends a fight the fallen lost; undo takes it back. A new PC gets one advancement roll per session already played, on the profession's skills in turn, and heroic abilities picked by seeded dice up to the most an earlier PC had. The creation draft is kept beside the story, not in the game state.

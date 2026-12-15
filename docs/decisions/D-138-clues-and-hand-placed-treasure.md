# D-138 · Potions, clues and treasure placed by hand

**Date:** 2026-12-15

**Amends:** D-134 and D-135 (special finds). Issue #589.

**Decision:**
- **Potions.** A healing potion heals as its base item does: its base must be an item the rules heal with (such as the pack's healing potion), and code refuses any other. A curing potion ends a poison; with none, it ends one condition (the one the player names, else the first). A spell potion casts its spell once, as a scroll does (D-137). Each is gone after one use. Drinking or giving one is the ordinary "use item" action.
- **Clues lead to a place by its ID.** A clue find keeps `points_to`, a place in the setting. A clue drawn from the deck gets one from code: a location the party is not in, picked with the turn's dice (golden rule 3). While the party carries the clue, the narrator is told where it leads, and the player sees "Points the way to <place>". It has no other rules effect.
- **Hand-placed treasure.** A setting place may list `specials`: named treasures with name, history, category, item and effect (and spell, skill or `points_to` as needed). Code lays them at the place the first time the party is there, after the rules check them like any special find; a treasure that fails the check, or whose name is already in play, is left out. They keep their name and history, so the AI never renames them.

**Why:** The adventure books place set-piece treasures by hand and use maps and keys to lead the party on; these keep those in pack data and code. Rules out: the AI deciding a potion's strength or where a clue leads.
**Status:** accepted

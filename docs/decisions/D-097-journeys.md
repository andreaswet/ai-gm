# D-097 · Journeys by the shift

**Date:** 2026-12-09

**Amends:** D-030 ("travel between places" was left open), D-057 (time outside fights).

**Decision:**
- **A journey is kept by code.** The GM names where the party is headed and how far it is in km, judged from the setting map or the story, once, with a reason. Code keeps the journey on each traveller (`journey`: where to, total km, km done, lost) and plays it one shift per `travel` action. When the km are covered, the brief says they arrive; moving the scene is still the extractor's job, as for any arrival.
- **Who travels:** the actor, the party present and companions present, together. A long journey to a far part of the world can still be a cut with `pass_time` (the book allows this).
- **Pack data, code effects.** `[journey]` gives the km per shift on foot and mounted, the shifts a day, the most with a forced march and its condition, the pathfinding skill, a map item (a bane without it) and a spyglass item (a boon), terrain kinds (share of the distance, whether it is a road or path, whether it gives a bane) and a mishap table. Mishap rows use a fixed set of effects code implements: half or no progress, lost, who is hit, a roll (only failures suffer; with `help` a success lets the others roll again with a boon; with `repeat` failures take conditions until free or gone), damage with items that reduce it, a condition, an item that spares its carrier, an item that becomes another, a random item lost. Real numbers and the book's table stay in the private pack.
- **Per day:** code counts each traveller's shifts of travel that day. Past the normal number, the player must ask for a forced march; it gives the pack's condition, is refused to anyone who already has it, and nobody goes past the most. Weapons in hand are put away for the march. Over-encumbered travellers roll to move on, as before.
- **Pathfinding:** none on a road or path. Otherwise the pathfinder rolls each shift; a natural success doubles the shift's distance and a failure rolls a mishap. A lost party makes no progress until the pathfinder finds the way again.
- **Mounts and vehicles:** `[mounts]` lists animals and vehicles (riders, extra carrying rows, animals needed to pull). Riding needs a seat on an animal for everyone; vehicles add rows only when pulled, and don't make the party mounted.
- **Encounters** on the way are the GM's call in the next turn; there is no random encounter table in code (D-072). Amended by D-119: code now rolls when one happens; the GM still decides what it is.
- Mishaps that need rules owned elsewhere (cold, a savage animal) are told to the GM in the row's text; the GM then calls the cold roll or starts the fight.

**Why:** The book runs journeys by the shift with fixed numbers, rolls and a mishap table. Keeping distance and progress in code stops the narrator from losing track of how far the party has come (golden rule 7). The GM's judgement stays where the book leaves it to the GM: distances on a rough map, terrain, and what is met on the way.

**Status:** accepted

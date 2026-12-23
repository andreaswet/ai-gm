# D-249 · Places keep the map they were fought on

**Date:** 2026-12-23

**Builds on:** D-236 (finished maps are saved), D-245 (the map maker).

**Decision:**
- **When a fight on a board ends, its map is saved on the place,** as the fight left it. It is the finished map, not a seed, so a new version of the map maker or the pack never changes an old place. This holds for made maps and for a pack's ready boards.
- **One map per kind of ground at a place.** A second street fight in a town is on the same street; a fight on its beach gets a beach. The GM is told which grounds were fought on here before. With no word from the GM, code takes the last one.
- **Nothing is kept for a whole region.** A forest a week across isn't one battlefield. A region's own ready board is kept.
- **A list of lasting changes goes with the map:** `opened`, `fallen`, `broken`, `burnt` and `dropped`, each with its square. The map itself already shows the change, so the rules read only the map; the list is for telling and drawing what happened. Today fights open doors and leave bodies. Breaking and burning come with breakable objects (#904), which writes to the same list.
- **Walking through a door opens it,** and it stays open. An open door no longer blocks sight. The ruleset says what opens (`Ways.opens`), so core knows no doors.
- **A body stays while its character is dead and was last seen where they fell.** Someone brought back to life, or carried away, is no longer lying there. A body is no obstacle: neither book makes it one.
- **On a made map the sides start on new squares** each time, fitting how the new fight starts. A ready board keeps its own start squares.
- **Where the living stood is dropped** when the fight ends, as before.

**Why:** Andreas wants a place he returns to to be the same place. This rules out saving only a seed, a battlefield per region, and closing doors behind people, for which there is no action yet.

**Status:** accepted

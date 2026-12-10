# D-106 · The last heroic abilities

**Date:** 2026-12-10

**Builds on:** D-093 (abilities), D-096 and D-097 (camp, food), D-095 (water), D-101 (magic).

**Decision:** The abilities D-093 left waiting get effects of their own, still as pack data:
- **Camp** (`camp`): a shift rest in the wild needs no roll to make camp. A free one always
  works; a paid one is named on the rest (an NPC uses it while its WP lasts). Camp is still
  rolled per sleeper (D-097), so the ability helps its user, and a tent they carry shelters
  the others as on a success, unless the pack marks it `own_only`.
- **Cooking** (`cook`): named on the cooking; no roll.
- **Safe in water** (`water_safe`): not an action, only in the water; until the next upkeep
  (the end of the turn, or of the round in a fight) the user has no water bane, can shoot,
  moves at full speed and makes no heavy-armor or breath roll and no drowning.
- **Far shot** (`far_shot`): named on a shot past the weapon's range, that shot has no range
  bane (still at most twice the range); paid per shot. Used on its own, the GM tells what the
  user sees far away.
- **Instruments**: an item's `inspire_wp` caps an `inspire` ability's cost and its
  `inspire_reach` widens how far foes are reached (the ability's own `reach`; 0 is every foe).
  The player may name the instrument; otherwise code picks the cheapest, then the farthest.
- **More schools**: a `school` ability may be held more than once; each copy lets one school
  be learned (D-101). Code keeps the schools learned that way in `talent_schools`.

**Why:** The rules these abilities need now exist, so they can be kept by code (golden rules
1 and 7) instead of being greyed out.

**Status:** accepted

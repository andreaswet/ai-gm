# D-111 · Animal companions and disguises

**Date:** 2026-12-10

**Builds on:** D-093 (abilities), D-067 (companions).

**Decision:**
- **Animal companion** (`animal_companion`): a stretch and the ability's WP make an animal in
  the scene (never a monster) a companion of the party, kept as `pet_of` its owner. One at a
  time per owner. It scouts and leaves as the GM tells, through the usual companion rules.
  In a fight it attacks only when the player sends it, and each attack costs its owner the
  ability's `amount` in WP (not an action). Code refuses the attack without the WP.
- **Disguise** (`disguise`): a stretch and the WP to take the looks of a person; when both
  sheets have a kin it must match. The sheet keeps whom the character looks like until they
  drop it or are seen through. The GM calls `see_through` when someone who knows that
  person sees them close; code rolls the onlooker's skill named by the ability's `roll`.
- **"At a crossroads" abilities stay GM-told** (`gm`): the book means any choice of ways,
  not only on a journey, so code doesn't tie them to the journey rules.

**Why:** These abilities were only told by the GM. Keeping the companion, the cost of
sending it, and the disguise on the sheets makes them part of the game state (golden rule 7).

**Status:** accepted

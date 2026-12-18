# D-199 · The prep step adds the sites its adventure needs

**Date:** 2026-12-18

**Amends:** D-195 (the prep step) and D-167 (new-place tables).

**Decision:**
- **New sites.** A prep proposal may add up to two `new_sites`, each with a name, the region or location it lies inside, and one line of description. Code makes each a place like any other (golden rule 7): an ID from the name, refused when a place already has that name or the parent isn't a place the game holds. Moves, heads and clues may then name the site.
- **Sites fit the land.** The prep prompt shows each region with its description, and asks that a new site fit it (a forest site in a forest, a swamp site in a swamp).
- **Pack tables still seed.** Where the party's region has a `[[new_places]]` table, code rolls it before prep with seeded dice, and the prompt asks for a new site built from the roll.
- Prep still prefers places the game already holds when one fits.

**Why:** Andreas asked for adventures that aren't limited to places the party already knows, and for new places that make sense where they lie (2026-12-18).

**Status:** accepted

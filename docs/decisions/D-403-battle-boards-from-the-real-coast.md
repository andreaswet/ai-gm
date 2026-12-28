# D-403 · Battle boards are built from the real coast, apart from the Caribbean map

**Date:** 2026-12-28

**Amends:** D-400. Its battle rules stand: turn-based by the rulebook, the coast on its right side, 15 m a hex, depth stops ships. This changes where the board comes from, one depth number and the look.

**Decided by Andreas (2026-12-28):**
- **The Caribbean map has simple, board game style islands,** drawn larger than life, and its camera comes no closer than a whole island.
- **The water looks like photo B** (Shroud Cay, Exuma, by James St. John, CC BY 2.0): bright turquoise over sand, darker over reef and seagrass, strong blue where it is deep, and a little greener close up. The dark seagrass patches stay. Map and battle look alike.

**Follows from that** (easy to change):
- **The board is a scene of its own,** not a zoom into the map. Real land and depth, at true scale, are kept in their own data, apart from the drawn islands. Anything on the map about where a ship can sail reads that data too.
- **Finding the place:** each drawn island knows which real island it is, where that lies, and how much larger it is drawn. When a fight starts, the ship's side of the nearest island and its distance from the shore, divided by that enlargement, give a place on the real coast. The board is built there. Raw map positions are not used, because islands can be moved on the map.
- **An island without real data** uses its drawn outline, scaled down by its enlargement. Its depths come from a simple rule in code, deeper the further from the shore, until real data is added.
- **Water needed** by galleons, men-of-war and ships of the line is 7 m, not 6: a large ship of the line drew about 22 feet (6.7 m). The 2 m and 4 m groups stand.
- **Water a ship can't enter is always marked on the board,** since dark patches can be shallow and players can't judge depth from the colour.

**Why:** a coast seen on the map must be there in the fight (D-400), and an island drawn larger than life can't give that at 15 m a hex. This rules out boards cut from the drawn islands where real data exists, and depth read from colours.

**Sources and guesses** for ship depths, sails, shores and seabed are in the project files, `naval-battles/research.md`.

**Status:** accepted

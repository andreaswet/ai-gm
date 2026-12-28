# D-405 · The Caribbean map follows the book's hexes, with islands as pieces

**Date:** 2026-12-28

**Completes:** D-403, which says that the map has simple islands drawn larger than life. This says how large, and where they stand.

**Decided by Andreas (2026-12-27 and 28):**
- **One map on a very large table.** Zoomed out you see the whole Caribbean; zoomed in you see an island with its town. The camera never comes down to single streets.
- **The map must not seriously break the book's rules.** New Providence lies inside one hex, as on the book's map.
- **A town is a simple model made of reusable parts,** larger than life but not too big for its island. Two pictures of towns in Crusader Kings 3 show what Andreas imagines; they are a reference only.
- **Towns differ by who built them.** A rich Spanish town like Havana looks nothing like a poor wooden one like Nassau.
- **A proper plan and thorough research come first,** so that little has to be changed later.
- **About 30 towns** on the whole map.

**Follows from that** (easy to change):
- **Each town gets a plan from above,** based on sources, before it is built in 3D. It is one compact group of many tiny houses with a few landmarks, and each kind of town has its own building set.
- **The book's hex grid is the frame.** A hex is 50 miles. The real coasts are shifted smoothly, by up to 57 miles, so that every town of the book stands in the same hex as in the book. Sailing is counted in the book's hexes and days, never measured on the drawn islands.
- **Sizes:** the mainland, Florida, Cuba, Hispaniola, Jamaica, Puerto Rico, Andros, Trinidad and Gonâve keep their true size. The other islands are drawn about 1.2 to 4.4 times larger, only as much as they need to be seen, and never so that one closes a sea route. About 1,000 tiny ones are left out.
- **Zoomed out, a town is a flag and a name.** Its model appears as you zoom in, because at true map size it is about a tenth of a hex wide.
- **One scale within a town.** Houses, streets, trees, piers and ships in the harbour are enlarged by the same number, 16 times for Nassau. Only landmarks and signs that must be seen, such as the fort's flag, may be larger.
- **Checked by code before a picture is shown:** no buildings touch, every pier runs from land into water that is deep enough, and boats float unless they are wrecked or beached on purpose.

**Why:** the book's rules count hexes and days, so the hexes must be right even where geography gives way. At true size, New Providence would be a dot and its town could not be seen at all. This rules out a map at true scale with a smooth zoom down to street level, and town pieces placed at random.

**Not decided here:** which towns to add beyond the book's own.

**Where things are:** the map, its plan and scripts are in the project files, `caribbean-map/`. The book's grid and place list stay out of this repository (golden rule 5).

**Status:** accepted

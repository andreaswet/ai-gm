# D-420 · 39 destinations on the Caribbean map, and then no more

**Date:** 2026-12-28

**Amends:** D-409, which says 30 towns and that no two towns share a hex; and D-405, which says about 30 towns and where the map ends in the north.

**Decided by Andreas (2026-12-28):**
- **39 places a ship can sail to, with 42 settlements to model.** That is the 30 towns of D-409, St Augustine, and eight more: Matanzas, Fort Royal on Grenada, San José de Oruña, Coro, Mérida, Saint-Louis, Cape Gracias a Dios and Matina.
- **The map reaches further north** to make room for St Augustine and more of Florida.
- **Two settlements may share a hex and count as one destination.** Zoomed out they have one name and two flags. Zoomed in, the flags move to their real places and both names show. The pairs are Kingston and Port Royal, Caracas and La Guaira, and Panama and Portobelo.
- **The list is closed.** No more settlements for the foreseeable future.
- **The map is built in sections, one at a time, all with the same amount of detail.** Section 1, the Bahamas and all of Florida, is finished first.

**Follows from that** (easy to change):
- **Western Cuba was already begun,** so its known faults are fixed alongside section 1. No other section starts before section 1 is finished.
- **Two hex rows are added at the top.** Every old hex keeps its number; the new rows are 0 and -1.
- **Sailing uses only the harbour.** The second town of a pair is reached over land and is never a destination of its own, so the book's rules for hexes and days are untouched. Voyages between the book's nine towns take as long as before.
- **Panama is reached by the mule road only.** The Pacific is not part of sailing in the Caribbean.
- **Inland towns have a landing place on the coast:** for example Sisal for Mérida and Puerto de España for San José de Oruña.
- **Cape Gracias a Dios is a Miskitu settlement,** under its own flag and not drawn as a colonial town.
- **Veracruz lies outside the map.** A sign at the western edge points there, and ships can leave and arrive that way.
- **Flags at the start:** Spain 20, England 6, France 6, the pirates 3, Holland 2, Denmark 1, the Miskitu 1.
- **A second town is data, not a special case:** a destination has a list of places, and one of them is the harbour. The same can be used for other neighbours.

**Why:** large parts of the coast were empty, above all Central America, and the longest way from one port to the nearest other one was 13 hexes. Now it is 9. A closed list lets every place get a model of the same quality. This rules out a separate sailing destination for a town that shares its harbour with another.

**Where things are:** the plan, the list and the sources are in the project files, `caribbean-map/towns-research/39-destinations/`. The book's own place list stays out of this repository (golden rule 5).

**Status:** accepted

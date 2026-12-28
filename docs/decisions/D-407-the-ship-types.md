# D-407 · The ship types, and how large they are drawn in a battle

**Date:** 2026-12-28

**Amends:** D-400, which draws ships "a little smaller than life, so that each fits its hex". Large ships now stick out past their hex, and are drawn at under half their true length. The rest of D-400 stands.

**Decided by Andreas (2026-12-28):**
- **No ships lie in Nassau harbour** until all the major ship types have models.
- **The list of types** is approved: the rulebook's own types and one addition, a three-masted merchant ship.
- **No ship model is built** until Andreas says so.

**Follows from the list** (easy to change):
- **The merchant ship** uses the fluyt's numbers in battle, so it needs no new rule. It needs 4 m of water. Schooner, snow, ketch and pink wait.
- **The undead variants** are new looks on hulls we already have, and don't hold up the harbour.
- **The brigantine is rebuilt shorter,** about 20 m. Today's is 29 m on deck, which looks too long for the period.
- **Galleon, man-of-war and ship of the line stay outside Nassau harbour,** because they need 7 m of water (D-403).
- **`cannons` in the rules pack follows the models** when they are built: frigate 24, merchant ship 18, man-of-war 50, galleon 64, ship of the line about 70. The fluyt keeps 14. The ship of bone and the vessel from the deep follow the frigate and the galleon.
- **One Blender master for each type, at true size.** A detailed copy for battles and a light one for the map and harbours are made from it, so both show the same ship. File formats follow D-402.

**Size on the battle board** (easy to change):
- A ship **stands on one hex**, and every rule counts from that hex. The hex is marked under the ship.
- Hulls up to 13.7 m are drawn at true size. Longer ones are drawn `14.4 × (length / 16) ^ 0.3` metres long, with height and width shrunk by the same share. A 16 m sloop becomes 14.4 m, a 28.5 m frigate 17 m and a 46 m ship of the line 20 m. The largest reach 2.3 m past their hex at each end. Lengths leave out the bowsprit, which may reach over a neighbour.
- **Hulls that would cross are moved apart in the drawing,** never in the rules. This happens bow to stern: two ships of the line need about 4.5 m more between them, so each moves about 2.3 m. A sloop and a ship of the line need about 2 m. Where there is room, a gap of about 1 m is left between the hulls. No ship is drawn more than 7 m from the middle of its hex, so it always lies over its own; that is just enough for four of the largest in a row, without gaps. Beyond that, hulls may touch.
- **Next to land,** a large ship is moved away from the shore in the same way.

**Why:** at true size a ship of the line covers three hexes, but the rules move every ship as one hex. Shrinking all ships equally makes a sloop 5 m long and hard to see. Drawing all of them one hex long needs no moving apart, but makes a sloop look as big as a galleon. This rules out ships that take up several hexes.

**Where things are:** the list with sizes, sources and guesses, the period pictures and the board test are in the project files, `ships/`. The rulebook's numbers stay out of this repository (golden rule 5).

**Status:** accepted

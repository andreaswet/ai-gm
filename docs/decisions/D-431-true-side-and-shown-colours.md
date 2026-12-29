# D-431 · A ship has a true side and the colours it shows

**Date:** 2026-12-29

**Completes:** D-414 (ships on the map).

**Amends:** D-424 and D-427, where a ship's flag was one setting. It is now chosen by nation and role.

**Decided by Andreas (2026-12-29):**
- **Flags follow role as well as nation.** "The flag set should pick the ensign, bow flag and pennant together: merchant, navy or pirate."
- **False colours are allowed.** "Pirates often flew a friendly flag until they were close, then raised their own. Letting the GM swap flags mid-scene would be both accurate and great drama."

**Follows from that** (easy to change):
- **Code keeps two things for each ship:** its true side (nation and role, and for a pirate perhaps a flag of their own) and the colours it shows now. Changing one never changes the other.
- **Which colours exist is one table,** kept with the ship models, and code offers only those. Not every side has all three roles. Only warships fly the long pennant.
- **No flag is a choice too,** and says nothing about the ship. It is also what everyone sees for a moment while the flags are changed.
- **The players see only the shown colours.** The screen and the story say what a ship shows, never what it is, until the crew has found out. The true side is not sent to the screen before that.
- **The game master knows the truth, but each captain acts on what that captain knows,** as people do in D-070. Code keeps which crews know a ship's true side. What a crew has found out stays known, and can spread as news.
- **The game master can change any ship's colours at any moment.** Code gives every ship a true side when it is created, and the ship shows it unless the game master chooses otherwise. The game master can change the true side until the players first see the ship. After that only a change of owner changes it. The ship's purpose (D-414) can still change.
- **The players can change their own colours** to any set of flags they have on board, bought or taken from a captured ship. In a sea fight that is free, once a round.
- **House rules for Pirate Borg,** with the numbers in the private pack:
  - Fooling another crew is a Presence test when they are near enough to read the flag, and again within hail. A harbour counts as within hail, and takes one throw. It is harder if the flag doesn't fit the ship, and harder still if they have met it before. The players are told only whether the crew believed them, never the number, unless they already know that this crew has met them. This is the same for every crew, so a hidden number gives nothing away. The second throw comes only if the first succeeded. A crew that is fooled lets the ship come close. A crew that is not knows the flag is false, and acts on it.
  - Within hail a hero may study a ship, once each time they meet it. The throw is the same whether the colours are true or false, and a failure says only that they can't tell.
  - Navy ships show their true colours before their first shot. The players may break that rule, and survivors can tell of it.
  - The first time in a fight that the black flag goes up, the other crew may test its morale, as in the rulebook.
- **Nothing is built until the 3D map is finished,** as for the rest of D-414.

**Why:** a flag that can lie turns every sail into a question, for both sides. If code kept only one flag, either the screen would give the truth away or the game would forget it. This rules out a label that says who a ship is, and captains who see through a disguise because the game master does.

**Documented:** warships had to hoist their true colours before the first shot ([US Navy history](https://history.navy.mil/browse-by-topic/wars-conflicts-and-operations/world-war-i/history/laws-of-naval-warfare.html)), and some pirates flew a friendly flag to get close ([Royal Museums Greenwich](https://www.rmg.co.uk/stories/maritime-history/pirate-flags-decoded)). British merchants were forbidden any pennant by royal proclamations of 1694, 1702 and 1707 (W. G. Perrin, British Flags, [Gutenberg 46370](https://www.gutenberg.org/ebooks/46370)). The tests are ours.

**Where things are:** the full plan is the document "Living ships on the map" in the project. The flags and their names are in the project files, `ships/flags-notes.md`.

**Status:** accepted

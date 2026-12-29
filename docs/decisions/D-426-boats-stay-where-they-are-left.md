# D-426 · Boats stay where they are left

**Date:** 2026-12-29

**Completes:** D-414 (ships on the map) and D-123 (a ship is a place).

**Andreas asked (2026-12-29):** "I'd make towed boats, launched boats and abandoned boats persistent physical objects in the world."

**Follows from that** (easy to change):
- **A boat is a small ship:** a place with a `ship` block, like any other ship (D-123). It is always in one of four states: with its ship (towed or on deck), launched, left, or adrift. What lies in it stays in it.
- **Code keeps it** (golden rule 7). It is never removed because the story has moved on, and undoing a turn puts it back.
- **House rules for Pirate Borg,** not from the book. Which ships have which boats, and all numbers, go in the private pack:
  - Pulled up on a beach, a boat is safe from the sea. Tied in the water, it may go adrift on a day with a thunderstorm there. Left loose, it goes adrift at once.
  - A boat adrift moves with the wind, a hex a day, until it reaches a coast.
  - A ship that fails its test in a thunderstorm (D-417) loses the boat it tows, which goes adrift.
  - When a ship sinks, its boats float free, and survivors in them can carry the news.
- **The game master decides if someone takes a boat,** but only people who could have reached it, and they leave a sign the players can notice. Code checks who could, and moves the boat.
- **The map shows what the crew knows** (D-414): where they last saw their boat, not whether it is still there. Throws for a boat out of sight are seeded and logged, but not shown.
- **A boat keeps its ship's name, paint and wear, and has a number of its own** (D-424), so a boat that is found tells where it came from.
- **Other ships' boats are only drawn** until someone launches, takes or leaves one. From then on the game keeps that boat too.
- **Nothing is built until the 3D map is finished,** as for the rest of D-414.

**Why:** a boat that is still on the beach, or isn't, makes the world feel real and gives the players a reason to hide it, guard it or go looking for it. Making it a ship reuses what the game already has. This rules out boats that vanish or appear to suit a scene, and keeping every boat in the Caribbean in the saved game.

**Where things are:** the full plan is the document "Living ships on the map" in the project.

**Status:** accepted

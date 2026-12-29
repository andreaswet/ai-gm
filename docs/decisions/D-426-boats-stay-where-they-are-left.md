# D-426 · Boats stay where they are left

**Date:** 2026-12-29

**Completes:** D-414 (ships on the map) and D-123 (a ship is a place).

**Andreas asked (2026-12-29):** "I'd make towed boats, launched boats and abandoned boats persistent physical objects in the world."

**Follows from that** (easy to change):
- **A boat is a small ship:** a place with a `ship` block, like any other ship (D-123). It is in one of five states: with its ship (towed or on deck), launched, left, adrift or sunk. What lies in it stays in it, but when it sinks, what floats is left on the water. A sunk boat is kept in the saved game as sunk, not removed.
- **The people in a boat are its crew,** and an empty boat has none. The party's ship stays their own ship while they are in a boat.
- **Code keeps it** (golden rule 7). It is never removed because the story has moved on, and undoing a turn puts it back.
- **House rules for Pirate Borg,** not from the book. Which ships have which boats, and all numbers, go in the private pack:
  - Pulled up on a beach, a boat is safe from the sea. Tied in the water, it may go adrift on a day with a thunderstorm there. Left loose at the shore, it goes adrift the first time the wind blows off the land; left loose at sea, it is adrift at once.
  - An empty boat adrift moves with the wind, a hex a day, until the wind drives it ashore. Without wind it lies still. Off the map's edge it is marked lost, not removed. The book's rule that wind doesn't affect some boats is taken to hold while they are rowed.
  - A ship that fails its test in a thunderstorm (D-417) loses the boat it tows, which goes adrift.
  - When a ship sinks, its boats float free, and survivors in them can carry the news.
- **The game master decides if someone takes a boat,** but only people who could have reached it, and they leave a sign the players can notice. Code checks who could, and moves the boat.
- **The map shows what the crew knows** (D-414): where they last saw their boat, not whether it is still there. The real place is not sent to the screen. Throws for a boat out of sight are seeded and logged, but not shown.
- **A boat keeps its ship's paint and wear** (D-424), and the game remembers which ship it belongs to. No name is painted on it, since Andreas wants no painted names on the models. The players recognise a boat they find by its colours, and code never tells them its ship unless they have a way to know.
- **Other ships' boats are only drawn** until someone launches, takes or leaves one, or their ship sinks. From then on the game keeps that boat too.
- **Nothing is built until the 3D map is finished,** as for the rest of D-414.

**Why:** a boat that is still on the beach, or isn't, makes the world feel real and gives the players a reason to hide it, guard it or go looking for it. Making it a ship reuses what the game already has. This rules out boats that vanish or appear to suit a scene, and keeping every boat in the Caribbean in the saved game.

**Where things are:** the full plan is the document "Living ships on the map" in the project.

**Status:** accepted

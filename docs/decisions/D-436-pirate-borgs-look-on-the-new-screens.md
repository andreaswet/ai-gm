# D-436 · Pirate Borg's look on the new screens

**Date:** 2026-12-29

**Decision:** The page with the interface that Andreas tried is the look to build into the real game. They said yes to it on 29 December, after four rounds of pictures. It refines the ship's wheel (D-421).

- **Materials:** dark teal panels with a faint grain, one muted antique brass, mahogany, and the ink of old paper. The wheel is the most decorated thing on the screen. Portraits are small ovals with a thin brass rim.
- **Lettering:** IM Fell French Canon for headings, names and commands, Spectral for everything that is read. At 1920 x 1080:

| What | Size |
|---|---|
| Place | 34 px |
| Panel heading | 23 px |
| Story and speech | 20 px, line height 1.45 |
| Commands on the ring | 23 px |
| Other information | 16 to 17 px |
| Shortcut keys | 14 px |

- **The whole interface scales with the screen:** a tenth smaller below 1700 px wide, a fifth larger at 2560 x 1440, and a size setting on top. No text goes under 13 px.
- **Colours:** panel `#0a1e25`, field `#143640`, ink `#eee4cb`, quiet ink `#d3c7a6`, pale gold `#d9c391`, brass `#a68a55`, words on brass `#1b1104`. Red `#e0664a` means danger and nothing else.
- **The ship's wheel, the ring, the mahogany rail and the list of enemy ships are there in sea fights only.** The ring holds Come about, Fire guns, Full sail, Board, Patch hull and Orders, with the key's number and no pictures. "Douse fire" and "Pump" come out only while she burns or takes on water.
- **A command that can't be used now stays in its place on the ring, dimmed,** and the rail says why. This is an exception to section 3 of the UI guide: the hand learns where each command is.
- **There are no suggested actions outside sea fights.** What the rules need, such as a target or a throw, still shows when it is needed. In the plain layout, which has no table to act on, the actions stay as they are.
- **Hexes show by situation:** none while exploring, very faint while an order is awaited, clear while a move is planned, only the firing area while aiming, faded for a throw, none in the clear view.
- **A move is shown before it is made:** a see-through ship on the chosen hex with her heading, the course, the hexes used and left, and what her guns reach from there. Warnings of shallow water tell only what the crew knows (D-422).
- **Each fact stands in one place:** the wind at the compass, the weather under the place's name, a ship's hull in the list or on the rail.
- **The clear view** hides everything with one key and brings it back as it was.
- **The game makes no sounds of its own.** There are named slots for Andreas's files.

**Why:** Andreas wants the world to be seen and the story to be read for hours, and an interface that looks like things an early eighteenth-century captain owned.

**What follows:** the look belongs to Pirate Borg's package (D-399). The shared screens name parts and never a game. It is built in steps: the look on the plain layout, the table, the sea fight, the dice box, the app. The phone gets its own layout with the table (#1337).

**Status:** accepted

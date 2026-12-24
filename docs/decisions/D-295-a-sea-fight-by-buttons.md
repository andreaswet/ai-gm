# D-295 · A sea fight is played by buttons, a whole round each

**Date:** 2026-12-24

**Builds on:** D-124 (one ship's turn per message) and D-255 (a docked panel). **Amends:** D-253 (a telling at the end of every round). Issues #1037 and #1038.

**Decision:**
- **A button says what the captain wants, and code steers.** Broadside, Close in, Board, Ram, Repair and Break away each play one round: code picks the moves and the crew's orders that suit it (`captain.py`), by the same rules as a typed turn. It picks them when the party's ship acts, since the enemy may have moved first. What can still be fired is fired. Typed moves and orders work as before.
- **The fight starts from the panel too.** While ships lie alongside at sea, a docked panel names them and has "Attack".
- **A ship that gave up can be boarded wherever she lies.** One that struck her colours or was wrecked out of reach got no choice at all, so she could not be looted. "Board" on the same panel lashes the two ships together. A wreck's crew still fights.
- **Hulls are bars in the panel**, ours first, then the enemies. The result strip has a row for each volley and each thing that befell a ship, in the order it happened.
- **The GM tells a sea fight only at big moments:** its start and end, a hull that falls to half or to nothing, a surrender, a sinking. A round at sea is one press, so a telling for every round would mean a wait after every press.
- **The crew's shape is said in words:** one line, "Fights worse: no rum, low spirits", in the fight and on the Map tab. The numbers stay out, since the chance to hit already holds them.
- **An enemy with no gun left that fires repairs them.** Else a fight against a wreck could go on for ever.
- **No clicks on the hexes yet.** A hex can be reached on several headings and the heading decides which guns bear, so each click would need a second pick.

**Why:** in the play-through of 2026-12-24 a sea fight had no buttons, didn't show the enemy's hull, and said only "Initiative: success" while the guns' hits were lost in the notes.

**Status:** accepted

# D-192 · Things in the way are game state

**Date:** 2026-12-17

**Amends:** D-179 (a task can block the way on). A pack's blocking tasks work as before.

**Decision:**
- **Made in play.** When the narration puts something between the party and a way on (a guard at a gate, a locked door, a drop), the extractor reports it: what it is, what it bars (a place, or the way on from here) and what would get past it. Code checks the report and keeps the obstacle on the place, in the same record as D-179's blocking tasks, so there is one way to block a route.
- **Code keeps the way shut.** While an obstacle is open, code refuses a move past it, whether the move comes from the rules or from the extractor. The party can always go back the way it came.
- **How the player's action meets it.** The intent step sees the open obstacles and says, for the one the player works at this turn, whether the action needs a roll, plainly meets what gets past it (the price paid, the key used), or can't work. Code opens the way only after a roll that succeeded or a met condition. The narration alone never opens it.
- **The narrator is told.** The brief lists what stands in the way here. The rule that a stated move is narrated through to arrival does not apply to a move code refused.

**Why:** Andreas approved this on 2026-12-17 after the research report. In play the hero walked past obstacles the narrator itself had described, because an obstacle existed in state only when a pack wrote it as a task. A game master asks "is it possible?" before "you arrive". Golden rule 7: code keeps the obstacle, not the narrator's memory. This rules out fixing it with another sentence in the narrator prompt, and a second kind of record beside tasks.

**Status:** accepted

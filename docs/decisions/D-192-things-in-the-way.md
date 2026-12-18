# D-192 · Things in the way are game state

**Date:** 2026-12-17

**Amends:** D-179 (a task can block the way on). A pack's blocking tasks work as before.

**Decision:**
- **Made in play.** When the narration puts something between the party and a way on (a guard at a gate, a locked door, a drop), the extractor reports it: what it is, what it bars (a place, or the way on from here) and what would get past it. Code checks the report and keeps the obstacle on the place, beside D-179's tasks, and refuses a move past it by the same rule. It is not a task: it has no fixed roll or count of tries, because the player may deal with it in any way that fits.
- **Code keeps the way shut.** While an obstacle is open, code refuses a move past it, whether the move comes from the rules or from the extractor. The party can always go back the way it came.
- **How the player's action meets it.** The intent step sees the open obstacles and says, for the one the player works at this turn, whether the action needs a roll, plainly meets what gets past it (the price paid, the key used), or can't work. Code opens the way only after a roll that succeeded or a met condition, or when the person who held it is dead. A met condition opens the way when the turn ends, and never when code refused what the party was to hand over (a toll it could not pay), so the party goes on past it on its next turn. The narration alone never opens it.
- **The narrator is told.** The brief lists what stands in the way here. The rule that a stated move is narrated through to arrival does not apply to a move code refused.

**Why:** Andreas approved this on 2026-12-17 after the research report. In play the hero walked past obstacles the narrator itself had described, because an obstacle existed in state only when a pack wrote it as a task. A game master asks "is it possible?" before "you arrive". Golden rule 7: code keeps the obstacle, not the narrator's memory. This rules out fixing it with another sentence in the narrator prompt.

**Status:** accepted

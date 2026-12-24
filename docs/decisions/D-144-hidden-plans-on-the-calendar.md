# D-144 · Hidden plans that move on the calendar

**Date:** 2026-12-16

**Amends:** D-127 ("no triggers that make things happen"). A pack's prepared campaign may now carry dated moves. Sites in any order, rumours, the tracker and "no forced scenes" stay.

**Decision:**
- **A plan is pack content.** A setting pack may give a plan: who wants what and why, a list of moves, each with a day on the game clock (D-039), a place, and the trace it leaves; the clues that point to it; and where it comes to a head. Neither the player nor the code's saved story sees the plan text; only the narrator brief gets what code releases.
- **Moves happen on days, not turns.** Code checks the clock after each turn and marks every move whose day has come as done (as D-084's appointments). Twenty turns in one evening move nothing. Code, not the AI, knows which moves have happened (golden rule 7).
- **Where it shows.** A move at the party's place may come into the scene that turn. A move elsewhere leaves its trace on that place (the narrator sees it on arrival, as D-127's place notes) and becomes news a fitting person present can tell later, which the extractor marks heard, as D-127's rumours.
- **Quiet scenes are protected.** In a quiet scene (D-071) nothing from the plan enters unless the player brings it up; a due move waits for the next scene that isn't quiet.
- **It comes to a head.** On the final move's day, the narrator is told it happens where the party is or on their way. It gives the player a hard choice, never a decision made for them.
- **Plans from play are later.** Only packs carry plans for now. A plan the AI writes itself for an unprepared game, and planned roads on a journey, wait until pack plans are proven in play-tests.
- **Rules-agnostic.** A general pack format in the core, with days in the ruleset's clock units. No setting names or campaign text in the repo (golden rules 2 and 5).

**Why:** Andreas chose this on 2026-12-16 after seeing a similar feature in another AI game master. A long campaign feels alive when the other side acts while the party is away. Keeping the moves in the pack and the dates in code stops the AI from forgetting or contradicting them (golden rule 7), the reason D-127 gave against an AI-kept plot. This rules out AI-written plans, branching scripts and moves counted in turns.

**Status:** accepted; moves that change people in D-332

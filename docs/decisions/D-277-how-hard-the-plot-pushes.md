# D-277 · The player chooses how hard the plot pushes

**Date:** 2026-12-24

**Builds on:** D-144 and D-195 (hidden plans on the calendar), D-193 (a stalled scene gets one move), #769 (a failed roll brings the plot closer).

**Decision:**
- Each campaign has one setting, Plot: Full, Gentle or Off. It is chosen on the new campaign form and changed behind the cogwheel in play. Full is the default and is how the game worked before.
- **Gentle:** the plans' days pass at half the speed, a failed roll no longer brings a plan closer, and a stalled scene gets its move after six turns instead of three.
- **Off:** the plans' days stand still, a move that was about to play out waits, no new adventure is written, and a stalled scene gets no move. What already happened stays in the world: traces, news and clues.
- The plans have days of their own, which fall behind the game clock. So a change loses nothing, and the plot goes on from where it stood. Groups' goal days follow the plans.
- At any setting, the record of what changed (D-195) gets a plan's move once the move is over, not while it still waits to play out. So nobody hears how it ended before it happens.
- Code does all of this. No prompt says how hard to push. A change made in play is saved as a turn of its own with no model call, as a bond is (D-104), so undo and replay keep it. Before the first turn but after a voyage, the change is kept with that voyage, and undoing the voyage undoes it too.

**Not in this:** place threats, omens, errands, the law, and people who come back. They answer what the party does, or belong to the setting.

**Why:** Andreas asked on 2026-12-24 for what the Voyage+ study found better than ours. Some evenings a player wants to wander.

**Status:** accepted

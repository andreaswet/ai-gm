# D-197 · A failed roll costs something real

**Date:** 2026-12-17

**Amends:** D-187 (a failed roll raises a place's threat). Issue #758.

**Decision:** A failed roll outside a fight always costs something that code applies, so failure is never only words.
- Where the party is at a place with a threat, the cost is the threat's rise, as D-187 already says.
- Elsewhere, when the turn took no game time, the pipeline asks the ruleset for the cost through a new optional protocol, `FailureCosts`. The ruleset returns the deltas and one line naming the cost; the narrator is told that line and adds nothing of its own.
- The d20 ruleset charges a stretch of time: lights burn down, hunger, injuries and everything else on the clock move with it, and appointments and deadlines come closer. A turn that already took time is not charged again.
- A ruleset without the protocol works as before. The core knows only that a ruleset may name a cost (golden rule 2).

Of the costs human game masters use (time, noise, a used-up item, a worse position, someone noticing), only time and a place's threat are backed by game state today. The others join the list when code keeps that state; until then the narrator must not invent them.

**Why:** In play a failed roll outside a threat place changed nothing: the narrator described a setback and the next turn began as if it had not happened. Golden rule 1 says outcomes are decided in code. A stretch is the starting price and should be tuned after play. This rules out the narrator choosing or inventing the cost of a failure.

**Status:** accepted

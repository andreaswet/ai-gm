# D-183 · A failed task try can spring a trap

**Date:** 2026-12-17

**Amends:** D-145 (hard tasks with steps at a place), D-179 (a task can block the way on).

**Decision:** A setting place's task may have a `trap`: a skill and damage dice, such as `{ skill = "Evade", damage = "2d6" }`. When a try at the task fails, code springs the trap on the character who tried, through the ruleset's `Traps.spring_trap` (the same roll a treasure's trap uses, issue #593): they roll the skill to avoid it, and on a failure take the damage, armor not helping. The narrator is told the result and only describes it, and the turn's outcome lists it like any other trap. A trap the rules can't roll (no such skill) is skipped. A successful try springs nothing.

**Why:** Andreas asked on 2026-12-17 that failed obstacle rolls at Deepfall waypoints have real consequences, not only a description. Golden rules 1 and 4: the harm is rolled and applied by the rules, never by the narrator. Reusing the treasure trap roll keeps the change small and the core rules-agnostic. Left out: poison or other harms on a task trap; damage only, until play shows a need.

**Status:** accepted

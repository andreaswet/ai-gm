# D-179 · A task can block the way on

**Date:** 2026-12-17

**Amends:** D-145 (hard tasks with steps at a place).

**Decision:** A setting place's task may say `blocks = true`. While that task is open, a party that began the turn at the place (or inside it) can't move to a new place made this turn, or to another place inside the same surrounding place (the next waypoint beside it). It can still go deeper into the place, back out to the surrounding place, or somewhere else that already exists, such as a mission's hub or home. Code refuses the move, whether it comes from the rules (a journey) or from the extractor. A task done this turn opens the way the same turn. While such a task is open the narrator's brief says the way on is shut and the intent model sees it marked on the task list.

**Why:** In the Deepfall Breach missions the AI let the hero walk straight through waypoints whose obstacle should stop them, such as the Charred Tomb's hidden door. Golden rule 7: code keeps the obstacle, not the narrator's memory. Tasks already count tries by code (D-145), so a flag on a task is the smallest change. Blocking only from the place itself keeps two blocking waypoints side by side from shutting each other. Left out: a set path order, so a party could still skip a waypoint it never enters; the narrator gets the mission path from the place notes.

**Status:** accepted

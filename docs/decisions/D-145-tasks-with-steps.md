# D-145 · Hard tasks with steps at a place

**Date:** 2026-12-16

**Amends:** D-127 (a prepared campaign's places), D-138 (setting content placed by hand).

**Decision:**
- **Pack content.** A setting pack place may list up to five `tasks`: an `id`, a `name`, the `roll` (a skill or attribute in the rules pack's words), the `successes` it needs, an optional limit of `failures`, the cost of each try (`time` on the game clock as an amount of a clock unit, `points` such as `hp` or `wp`, an `item` used up) and the `done` and `failed` texts. They are kept on the place's record under `tasks`, which only code writes.
- **A try is an ordinary roll.** While the party is at the place, the intent model may name an open task as `task`. Code asks the ruleset for its own action for that roll (`Tasks.task_action`), so pushes, boons and replay work as for any test. A try that can't be paid (no such roll, no item, too few points, a clock without that unit) is refused and the turn goes on as the player's words say.
- **Code counts.** After the roll, code adds a success or a failure, charges the cost (HP never to 0), and marks the task done or failed once. Progress survives across turns and undo, like any state.
- **The narrator describes.** The brief lists open tasks here with their count, and on a try what code counted and, once, the done or failed text.
- **Rules-agnostic.** The format is core; rulesets map the roll and the points. No setting text in the repo.

**Why:** Andreas chose this on 2026-12-16 after seeing a similar feature in another AI game master. A ritual or a cursed mechanism in an adventure takes several tries at a cost; keeping the count in code stops the AI from finishing it in one roll or forgetting it (golden rules 1 and 7). This rules out tasks the AI makes up during play, for now.

**Status:** accepted

# D-220 · Noise puts a place on guard

**Date:** 2026-12-22

**Amends:** D-047 (surprise at the start of a fight) and D-197 (what a failed roll costs).

**Decision:**
- **Code keeps an alert level per place,** 0 to 3, on the place itself, so it stays when the party leaves.
- **It rises** by the ruleset's `noise` on a failed sneaking roll (1, or 2 when the roll comes out at its worst; in d20 the pack's `combat.sneak_skill`), and by 1 when a fight begins there. Each day without a rise lowers it by one.
- **What it does:** at 2 (on guard) the party's surprise attacks at that place are dropped: nobody there is caught unaware. At 3 (on full alert), foes in a fight that begins there strike first by surprise. The narrator sees "Alert at <place>: …" in its brief while the level is above 0 and only tells it.
- Loud acts other than fights don't raise it yet: code can't tell them from the narration reliably. Add them when a ruleset can report one.

**Why:** The gameplay review (2026-12-21) found that a failed sneak cost only time, like a failed knot, and D-197 listed "someone noticing" as a cost to add once code keeps that state. Andreas chose this on 2026-12-22. Surprise is checked by the pipeline, so the effects work for any ruleset that reports `noise` (golden rule 2). This rules out the narrator inventing that guards heard something, and noise that changes nothing.

**Status:** accepted

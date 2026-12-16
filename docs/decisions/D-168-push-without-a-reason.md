# D-168 · Pushing needs no written reason

**Date:** 2026-12-16

**Decision:**
- **A button press is enough.** To push a failed roll the player picks a condition (or a way to pay) and presses Push. They write no reason, and the AI as GM no longer judges or turns down a push. Andreas chose this on issue #701: "A button press is enough."
- **The narrator explains the condition.** The narrator's brief says which condition the push cost and asks the story to show how pushing on leaves the character that way. The roll slip shows only the condition or the cost.
- **The judging path is gone.** No other choice used it, so `Choice.judge`, the `judge` prompt, the GM's rejection of an answer and the "The GM turned that down" notice are removed (golden rule 8). `Choice.ask` stays: other choices, such as a new weakness, still ask for a short answer.
- **Old turns still replay.** A turn logged before this decision has a `judge` call; replay skips it. A push that the judge turned down replays as accepted, since replay is a diagnostic and reopening a campaign uses the saved deltas.

Supersedes D-038 for the push's reason and the judge only: the rest of D-038 (the waiting roll, picks, replay, pushing in the d20 ruleset) still stands. Also supersedes the line in D-163 that kept the reason required.

**Why:** Typing a reason cost a few seconds on a phone at every push (issue #701, from #451). With two taps the push stays quick, and the narrator still makes it a story moment from the condition. This rules out a required reason and the AI turning a push down.

**Status:** accepted

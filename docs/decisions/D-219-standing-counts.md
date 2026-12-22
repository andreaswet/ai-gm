# D-219 · How people feel about the party counts in the rules

**Date:** 2026-12-22

**Amends:** D-032 and D-067 ("the score shapes the story only, never the dice").

**Decision:**
- **Joins and jobs need at least Neutral.** Someone whose relationship score is below Neutral (Wary, Unfriendly or Hostile) can't join the party as a companion and can't offer a job; code refuses the extractor's report with a reason. A person with no score yet counts as Neutral.
- **Social rolls lean with standing.** On a persuasion or haggling roll with someone (the opponent, or the trader of a deal), the ruleset adds a boon when they are Friendly or Close and a bane when they are Unfriendly or Hostile. Wary, Neutral and Warm add nothing. In the d20 ruleset these are the pack's `npc.persuasion` and `trade.skill`.
- The lines are the step edges the player sees on the people sheet. They live in `aigm.core.standing`, so a ruleset reads a person's standing without importing the pipeline (golden rule 2); the pipeline still keeps and prices the score.

**Why:** The gameplay review (2026-12-21) found that code kept a score for everyone and nothing read it: a hostile person could join, give a job or haggle at the normal price, so kindness and cruelty were flavour only. Andreas chose this on 2026-12-22. A boon or bane, not a refusal, keeps the dice deciding (golden rule 1). This rules out the narrator deciding on its own that someone refuses because they dislike the party, and a score that changes nothing.

**Status:** accepted

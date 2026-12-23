# D-154 · A short first sheet; the full sheet once a person matters

**Date:** 2026-12-16

**Amends:** D-068 (what step 1 and step 2 of a people sheet hold). Where they differ, D-154 wins.
D-068's other rules stay: code picks the personality type with seeded dice, each part is fixed once
written, roots name saved IDs, and step 2 comes when a person starts to matter.

**Decision:**
- **Step 1, when a person is first named,** writes a short sheet: `looks`, `public_life`, `voice`,
  `fighting`, `temperament`, hidden `wants` and `manner`, an optional `secret`, the `roots`, and the ruleset's
  `stats` when it has them. That is enough to play the person the same way each time and for code
  that reads `wants` (D-089) and `secret` (D-070).
- **Step 2, when they start to matter** (met again in a later scene, a relationship step, joining),
  writes the rest: `past`, `core`, `moment_of_truth`, optional `offers` and `romance`,
  as well as D-068's `trusted`, `likes`, `dislikes`, `teaches` and `link`. It must not contradict
  what step 1 wrote or the story showed.
- **Older saves** keep the full step 1 sheets they already have. At step 2 a field already on the
  sheet stays as written and isn't required; a new answer for it is ignored.
- **Retries are capped.** Like step 1, a step 2 that code refuses twice is not tried again, so a
  sheet the AI keeps getting wrong stops costing a call.
- Code checks both steps (golden rule 7): every required field present and within its word limit.

**Why:** Most named people are met once. Andreas asked that their hidden information, like their
description (D-152), start small and grow only as they matter. A short first sheet costs about half
the words to write, and the narrator reads less for every turn they are in the scene. This rules
out writing a person's past and secret history before the story shows they matter.

**Status:** accepted

# D-089 · People get a new want when theirs comes true or becomes impossible

**Date:** 2026-12-09

**Amends:** D-068 (`wants` was written once with the sheet).

**Decision:**
- The extractor may report `want_resolved` for a character whose sheet has `wants`: the `outcome` (`fulfilled` or `impossible`), a one-line `reason` from the story, and a required `new_want` within the sheet's 30-word limit for `wants`.
- Code sets the new want and moves the old one, with the turn, outcome and reason, to a hidden `past_wants` list that only code writes, like a group's `past_goals` (D-080). A row without a usable new want is rejected and nothing changes. A want changes at most once a turn.
- A passing mood never changes a want. `past` and `secret` stay fixed (D-068). Hidden fields never reach the browser.

**Why:** Agreed with Andreas on 2026-12-09 (issue 314): a person whose wish came true, or can never come true, should want something new, and the old wish is kept as history.

**Status:** accepted

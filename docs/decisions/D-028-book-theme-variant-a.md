# D-028 · Book theme variant A in the real game

**Date:** 2026-12-02

**Decision:**
- The web app uses **variant A, Single page** from `mockups/book/` (#72, #77): a light paper theme, the bundled OFL fonts, one narrow reading column, and the action box fixed at the bottom of the window.
- **Light only** for now. Other themes and a dark version wait until Milestone 1 is done.
- **Player actions** appear inline in Cormorant Garamond Italic (deep red), labelled with the character name and the turn.
- **Dialogue:** paragraphs in the D-026 form `Speaker (manner): "Words."` are shown as dialogue blocks, with the speaker in small caps and the manner in italics. Any paragraph that doesn't match is shown as ordinary prose, so a missed format never breaks the page.
- **Dice:** a turn that rolled shows a small roll card (what was tested, the odds word and the result, D-027). The full dice detail stays in testing mode.
- **Character sheet:** shows only what the game tracks (today, attributes and HP). Skills, items and abilities tabs come with Dragonbane.
- **Cast list:** names and roles only (D-025). HP bars wait for Dragonbane, because they would need a new rules-agnostic ruleset hook.
- **Mock data never ships:** no sample campaign names, "Chapter I" labels or links between variants.
- The build is split in two: part 1 is the theme and the play page, and part 2 is the journal, login and campaigns pages. `mockups/book/` is deleted in part 2, once the human has signed off by eye (Milestone 1, point 8).

**Why:** The human chose variant A from the mock pages on 2026-12-01. These choices keep the build inside Milestone 1 and golden rule 8 (no new ruleset interface, no second theme), while the page shows the narrator's D-026 dialogue lines and the D-027 rolls. This rules out a dark mode, HP bars and empty sheet tabs for now.

**Status:** proposed

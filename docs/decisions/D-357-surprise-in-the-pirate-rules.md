# D-357 · Surprise counts in the pirate rules

**Date:** 2026-12-25

**Builds on:** D-047 (the AI as GM says who attacks by surprise, and code checks it), D-122 (Pirate Borg's features), D-220 (a place on guard is not surprised). For issue #1149.

**Decision:**
- **Whoever attacks by surprise acts first.** `d20_dr` ignored the surprise until now and rolled for initiative, so foes the hero had crept up on could strike first. With a surprise there is no roll: the side that strikes unseen begins.
- **A feature can make more of it.** `surprise = { dr = -2, damage = "d2" }` eases the attack and adds dice of damage, before a critical hit doubles it. Pirate Borg's backstab uses this.
- **It lasts for the first round.** After that the foes know where everyone is.
- **Taking the feature again adds nothing yet.** The book draws a card for it, which the game doesn't do.

**How we read it** (easy to change): the book also names a distracted enemy. The game only counts foes who haven't noticed the hero as a fight begins, because code can't tell who is distracted later on.

**Why:** the ready-made hero's one skill was words only, and golden rule 1 says that rules are resolved in code. This rules out leaving the extra damage to the narrator.

**Status:** accepted

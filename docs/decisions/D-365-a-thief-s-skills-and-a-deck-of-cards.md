# D-365 · A thief's skills, and a deck of cards

**Date:** 2026-12-25

**Builds on:** D-122 (code reads the numbers a pack gives), D-360 (what a fight remembers). **Amends:** D-357 (a feature that makes more of a surprise now gains from being taken again). For issue #1161.

**Decision:** A `d20_dr` pack gives these skills their numbers, and code applies them.

- **A test can say what it is about**, such as traps or picking pockets. The model picks the subject from the pack's short list, and only a skill on that subject changes the DR.
- **A blow from the shadows** makes its own test first, by itself, whenever the target hasn't noticed the hero (the first round of a surprise, D-357). Passed, it is a sure critical hit. Failed, the ordinary attack follows. The chance on the button counts both.
- **A leap is a button of its own.** Its test replaces the attack roll, so failing it is a miss. On a board the hero must have moved this turn, because a leap needs a run-up.
- **Luck that comes back:** each point spent draws a card, also in defence. What the card did has a line under the turn. A joker can kill.
- **A brew for the blade:** a new batch at each dawn, and what is left of the old one is gone. While a serving is left, every melee hit uses one, without a button.
- **Taken again, some skills draw a card.** The deck is 52 cards and two jokers, the ace high, and it is shuffled for each draw. The sheet keeps how many black and red cards each skill has had, and says what the skill gives by now.

**How we read it** (easy to change): the book doesn't say what a failed leap does, whether poison is used up by a hit, or whether old grog keeps.

**Why:** These skills were only words for the narrator, so a thief played like anyone else. Golden rule 1: rules are resolved in code. This rules out asking the model whether a skill applies, other than what a test is about.

**Status:** accepted

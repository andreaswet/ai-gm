# D-065 · The dice panel shows ruleset-written roll cards

**Date:** 2026-12-09

**Decision:** The play page has a Dice drawer, opened from a slim "Dice" tab on the right edge of the screen, that lists every roll of the turns on the page, newest first. Each roll the ruleset can explain gets a card: who rolled against whom, an outcome badge, the roll broken into dice and modifiers, the roll against the number it needed with the margin, damage lines, HP before and after, and notes. The ruleset builds the cards with `Ruleset.roll_cards(resolution)`, which returns `RollCard`s from `src/aigm/ruleset.py`; the engine draws them without knowing what any word means. Cards are built from the saved resolution each time the page is drawn, so old turns get cards too and nothing about a turn's state or seed changes. Every die rolled also shows in a plain per-turn list, so a roll without a card is never hidden. The dice panel is for every player, not only in testing mode; the old testing-mode Dice list is gone.

**Why:** Players want to see why a roll came out the way it did. Putting every word in the ruleset keeps the core rules-agnostic (golden rule 2): a d20 roll-under card and a d6 pool card look different only because their rulesets write different lines. Building cards from saved details instead of storing them means a ruleset can improve its cards later without a migration; a turn saved before a fact was recorded just shows less, so `roll_cards` must never raise on missing or odd details.

**Status:** accepted (first merged as D-062, renumbered because D-062 was already taken). On wide screens, D-076 also docks the latest rolls beside the story.

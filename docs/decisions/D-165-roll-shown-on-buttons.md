# D-165 · The roll is shown on a button before the press

**Date:** 2026-12-16

**Decision:** A fight or rest button, and a Use or Cast button in the Abilities drawer, shows the roll its press will make under its label: the skill, the number to roll against and any boons or banes known now, such as "Blades 12 · bane: worn condition".

- **The ruleset says it.** An optional protocol, `RollPreviews.roll_preview(actor, button, option, state) -> tuple[str, ...]`, gives the roll in player words: first the skill and number ("Blades 12"), then one part per boon or bane ("bane: worn condition"). It is empty when the press makes no such roll. A ruleset without it shows buttons as before.
- **The session fills the button.** `Button.roll` holds the parts every option shares, joined with " · "; `Button.option_rolls` holds what each option adds, in the order of `options`, so a target button shows only what differs ("boon: Imp is prone"). Greyed buttons and intent buttons (which the GM judges, D-057) get no roll. The template only shows the text.
- **d20 reads the real roll.** Its preview presses the button and resolves the action on throwaway seeded dice, then reads the skill, number, boons and banes from that resolution's details. So the shown roll is the one the press then makes, with no second copy of the rules to drift apart. A press that a random step can stop first (a fall while closing in, a failed look in the dark) shows the roll that would follow it.

**Why:** Issue #583: the player should see what they will roll before they act, as dice games do. Keeping the words and the numbers in the ruleset keeps rules out of the core and the templates (golden rules 1 and 2). It rules out a template or the core working out a target number or naming boons and banes.

**Status:** accepted

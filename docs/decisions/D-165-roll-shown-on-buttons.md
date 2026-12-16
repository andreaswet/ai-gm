# D-165 · The roll is shown on a button before the press

**Date:** 2026-12-16

**Decision:** A fight or rest button, and a Use or Cast button in the Abilities drawer, shows the roll its press will make as one short line under its label: the skill, the number to roll against and a short count of the boons and banes known now, such as "Blades 12 · bane" or "Blades 12 · 3 banes". The reasons never go in the button.

- **The ruleset says it.** An optional protocol, `RollPreviews.roll_preview(actor, button, option, state) -> RollPreview | None`, gives the roll in player words: `parts`, the short pieces of the one line ("Blades 12", "3 banes"), and `reasons`, one line per boon or bane in the roll card's wording ("Bane: worn condition"). `None` when the press makes no such roll. A ruleset without it shows buttons as before. A reason names no target: the button already does ("Boon: prone", not "Boon: Imp is prone").
- **The session fills the button.** `Button.roll` and `Button.why` hold the line parts and reasons every option shares, joined with " · "; `Button.option_rolls` and `Button.option_whys` hold what each option adds, in the order of `options`, so a target button shows only what differs ("boon"). Greyed buttons and intent buttons (which the GM judges, D-057) get no roll. The template only shows the text.
- **Reasons go in a fold.** On the play page they sit in one fold under the action grid, beside "Not possible now (N)", closed by default: "Why these rolls (N)", one row per distinct list of reasons, naming the buttons it is for ("Attack, Topple: Bane: worn condition · Bane: a damaged weapon"). The Abilities drawer uses the same "Why these rolls (N)" fold for each hero, after the rows with buttons and "Used another way (N)".
- **d20 reads the real roll.** Its preview presses the button and resolves the action on throwaway seeded dice, then reads the skill, number, boons and banes from that resolution's details. So the shown roll is the one the press then makes, with no second copy of the rules to drift apart. A press that a random step can stop first (a fall while closing in, a failed look in the dark) shows the roll that would follow it.

**Why:** Issue #583: the player should see what they will roll before they act, as dice games do. Keeping the words and the numbers in the ruleset keeps rules out of the core and the templates (golden rules 1 and 2). It rules out a template or the core working out a target number or naming boons and banes.

**Status:** accepted

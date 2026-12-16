# D-163 · The phone fight panel folds after each result, and one choice can stand in for Continue

**Date:** 2026-12-16

**Decision:**
- **Folded on a phone.** After each result the fight panel on a phone (`max-width: 43rem`) starts folded to its one summary line, such as "Fight · Round 1 · your move" with the hero's HP. The player opens it for the buttons. The fold remembers nothing between turns: the story comes first every time. Wide screens and pages without scripts keep it open.
- **Order strip.** In a fight the panel shows a one-line strip above the actions: each fighter's short name (the first three letters, plus a trailing number such as "Wol 2", so foes of one kind stay apart) and HP, a mark once they have acted, the fighter whose turn it is stressed. Five fighters fit one line at 390 px; more wrap to a second. On a wide screen the strip is hidden, since the order card beside the story shows the same. The ruleset says who has acted with `PanelRow.acted`. The full order with each fighter's details stays in the "Order and this round" fold, without HP, so HP shows once.
- **Undo on a phone** sits in the settings menu, not under the text box, where it was cut off.
- **Each waiting choice shows its `hint` as one visible line** under its button. A choice with no options and no question is one tap; one with options or a question opens to ask for them.
- **`Choice.default`.** A ruleset marks a choice that does exactly what Continue does (skipping the pause). The page then shows that choice, as the default button, in Continue's place, so two buttons never do the same thing. Picking it ends the pause as Continue does, even when other choices (such as a shove) were open. In d20 that is "Take it" in a defence pause (a skipped defence takes the blow) and "Double dice" after a critical hit. Continue, when it shows, is the default button and says "Go on without any of these."
- **The written reason for a push stays required** (D-038). Whether to drop it is for the human to decide (#701).

**Why:** Issue #451 and the 15 December QA run: on a phone the open panel took most of the screen after every turn, the order list was cut off, Undo was cut off, and a defence pause showed "Take it" and "Continue" doing the same thing. The engine still knows no game words (golden rule 2): the ruleset says which choice equals Continue and what each choice does. This rules out a template that hides Continue by a choice's id.

**Status:** accepted; partly superseded by D-170 (the push no longer asks for a written reason)

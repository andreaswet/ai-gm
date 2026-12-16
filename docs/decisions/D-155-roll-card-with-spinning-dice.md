# D-155 · A roll card with spinning 3D dice

**Date:** 2026-12-16

**Decision:** Right after the player sends a turn that rolled, the play page opens one roll card over the story. Its dice are drawn in 3D, spin for about a second and a half and land on the faces the engine rolled. A click or tap on the dice (Space or Enter too) lands them at once. When they land, the card shows the ruleset's own outcome, lines, versus row and total, a "Read on" button, and a link to the turn's other rolls in the Dice drawer.

- **The dice only show a result.** The roll was made and saved by the ruleset before the page was drawn (golden rules 1 and 3). The page reads the faces from the card; nothing in the browser is random.
- **The ruleset names the dice.** `RollCard.dice` is a tuple of `CardDie(sides, face)`. The core draws "a die with N sides showing F" and knows nothing else. The card shown is the turn's first card that has dice, so a ruleset gives dice to the player's own rolls only, never to a foe's card.
- **Shapes.** d4, d6, d8, d10, d12 and d20 are drawn as solids by `static/dice.js`, with no new dependency. Any other size, and a roll of more than six dice, shows flat tokens with the numbers.
- **When it opens.** Only on the page that answers a sent turn (a mark in the browser's session storage, set on submit and cleared on load). Never on a plain page load, never when the turn was refused, and never with reduced motion: the roll slip, the docked rolls and the Dice drawer already tell the result.
- **Old turns.** Cards are still built from saved details (D-065). A turn saved before its dice were recorded shows what it has: the d20 ruleset falls back to the kept d20 without damage dice.

This is the one exception to "nothing floats over story text" in `docs/ui-guide.md` §1, which now says so.

**Why:** The human asked for dice that appear and spin on the screen, and to stop them with a click. A roll is "what just happened", so showing it first fits the guide's order. Keeping the dice as data on the ruleset's card keeps the core rules-agnostic (golden rule 2), and drawing them on a canvas from a list of corner points keeps the code small without a 3D library (golden rule 8). It rules out letting the browser pick a face, and a setting to turn the card off for now: reduced motion is the opt-out.

**Status:** accepted

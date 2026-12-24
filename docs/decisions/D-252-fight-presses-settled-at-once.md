# D-252 · Fight presses are settled at once, and the GM tells the round

**Date:** 2026-12-24

**Builds on:** D-236 (clicks are settled at once). **Amends:** D-056 (every press gets its own narration), D-244 (a walk shows the board, unless a telling is due).

**Decision:**
- **A press is a turn without words.** In a fight, a button press is played by the rules and saved as a turn of its own, with its dice, and without the narration or note-taking call. It shows its result at once. The press that starts a fight, a typed action and a press outside a fight are told as before.
- **The telling is a turn too.** When it is due, the page asks for it by itself: one narration and one note-taking call over every press since the last telling, saved as a turn with no action, no rules and no words of the player's. The rules' own upkeep, such as death rolls, and the foes don't run on it.
- **What is still to be told is read from the saved turns** (the latest ones with a result and no words). Nothing else is stored, so a fight saved in the middle of a round, reopened, or undone loses nothing.
- **Any told turn tells what is waiting.** A typed action in the middle of a round tells the presses before it first, so nothing is told twice or out of order.
- **The ruleset says when a telling is due** (`FightTelling`): the round ended, someone died, fell or surrendered, a ship sank or struck its colours, or an ability needs the GM's answer. A fight that ended is always told. A ruleset without this protocol has every press told.
- **What code does with the passing of time, places, plans and items runs with the telling,** measured from the state before the first press it tells. So a potion drunk by button is not taken again when the story mentions it.
- **A failed telling loses nothing.** The presses are saved. The page doesn't try again by itself: it shows a button.
- **Undo** takes back a telling together with the press that made it due. Otherwise the page would ask for the same telling again at once.
- **Foes' own choices still ask the model** where the ruleset asks for them (D-045), until foes follow aims in code (#917).

**Why:** A telling made in the same request as the round's last press would have kept the player waiting for the result of exactly the press that matters most, and in Pirate Borg almost every press ends the round. As a turn of its own, the result shows first, a failed model call never costs a roll, and the 3D view can play the moves while the GM writes. This rules out narrating a press on its own in a fight, and a separate store for what is still to be told.

**Status:** accepted

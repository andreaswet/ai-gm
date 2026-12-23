# D-243 · A move by button that rolls nothing shows the board, not the latest turn

**Date:** 2026-12-23

**Builds on:** D-241 and D-120 (moving does not end a hero's turn, so several move presses can follow each other).

**Decision:** After a button press that only walked, the page opens at the fight board, on the floor where the hero stands, and the board has the focus. That is: the same hero still acts, stands on another square, and no dice were rolled. Every other press, typed action and refused move goes to the latest turn as before.

**Why:** Each press loads the page again. Opening at the latest turn scrolled the board out of view, so the player had to scroll back up between two steps of one move. After such a move the board is the result. If foes moved and struck in the same press, dice were rolled, and the player reads what happened first (UI guide, section 1).

**Status:** accepted

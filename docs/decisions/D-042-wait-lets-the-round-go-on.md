# D-042 · Wait: a round can last more than one turn

**Date:** 2026-12-07

**Decision:**
- **Wait is a button, not an action.** The character swaps cards with a foe who has a later card and who has not acted this round. A character waits at most once a round. It costs nothing: they still have their action. Only foes can be swapped with; the other player characters stay passive (D-036).
- **The round goes on after a Wait turn.** The foes up to the character's new card act (the swapped foe now acts first), then the turn ends with the round still open: no new cards, no clock tick. The character's next turn is the same round, at their new card. The round ends after that turn, as before (D-041).
- **State:** the fight records who has `waited` this round, next to `acted` and `reacted`; all three start empty each round. Cards are swapped in the fight state, so a replay and a reopened campaign see the same order.
- Builds on D-041. "Hold back" stays as the button for doing nothing.

**Why:** The book lets a character wait to act later in the round (an optional rule, in by D-035). With one turn per round the swap would mean nothing, so the round has to survive a Wait turn. Keeping it in the ruleset's fight state needs no new engine call. This rules out ending the round on a Wait and swapping with player characters.

**Status:** partly superseded by D-044 (swapping with player characters, when the round ends) and D-048 (waiting more than once)

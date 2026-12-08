# D-044 · Shared party rounds: one turn per character, in card order

**Date:** 2026-12-07

**Supersedes:** D-041's "one turn is one round for the acting player character", and D-042's "only foes can be swapped with" and "the round ends after that turn". Builds on D-043.

**Decision:**
- **Everyone has a card.** When a fight starts, every player character (PC) present draws a card with the foes, whether or not the player wrote for them. Each round everyone draws again. A PC or foe who arrives mid-round gets a card from the next round.
- **One turn is one PC's card.** The fight keeps `acted`: everyone (PCs and foes) who has had their turn this round. The next turn always belongs to the first PC in card order who hasn't acted yet; the game stops there for the player's order. The foes with a lower card act first in that turn, then the PC, then the foes after them, up to the next PC who still has a turn. When no PC is left, the remaining foes act and the round ends: the clock adds one round and new cards are drawn.
- **The first turn of a fight.** The PC the player wrote for acts in that turn, after the foes with a lower card. A PC with a lower card who hasn't acted gets the next turn. This is the only time a PC can act out of card order.
- **Engine contract.** One new call, `Ruleset.turn_of(state)`: the PC whose turn it is, or `None` when the player may choose (no fight, or a ruleset without turns, such as simple d6). The pipeline plays the turn for that PC; a button pressed for another PC is refused. The core still knows nothing about cards (golden rule 2). `Panel` gets `log`, the round so far.
- **Reactions and help per PC.** A PC who has had their turn this round can't parry, dodge or help. A parry, dodge or help spends that PC's turn (D-041): when their card comes, they can only hold back or speak.
- **Wait.** A PC may swap cards with a foe or another PC who has a later card, hasn't acted and hasn't waited this round. Waiting twice stays out (#178).
- **Round log (D-043).** Each result (the PC's action, each foe's move and attack) is a short line in the fight's `log`, shown on the fight panel. It starts empty each round.
- **Not yet (next PR of #180):** foes still attack the PC whose turn it is. Next, the AI as GM picks each foe's target among the PCs in reach, with the round log in its prompt (D-036, D-043).

**Why:** The book has everyone in the fight draw a card and act once a round, with the player characters on equal terms. Stopping at each PC's card fits the engine's one-order-per-turn pipeline without a new kind of turn. A single `turn_of` call keeps the card logic in the ruleset. This rules out the player ordering several PCs at once (Andreas, 2026-12-07) and the pipeline knowing about cards.

**Status:** partly superseded by D-046 (the first turn of a fight) and D-048 (waiting twice)

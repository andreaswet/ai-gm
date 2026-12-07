# D-046 · Common foes share a card, and a fight's first turn follows the cards

**Date:** 2026-12-07

**Supersedes:** D-035's "NPCs share a card only when the fight would need more than ten", and D-044's "the first turn of a fight" (the PC who started the fight acting out of card order).

**Decision:**
- **Groups of common foes share one card.** Foes the story hasn't named and that have the same label (three "goblin"s) are one group: they draw one card and act on it together, in a fixed order. A named foe draws its own card. Code keeps each foe's group key in the fight state (`groups`), so later rounds and replays deal the same way. Past ten cards, the foes left still share the last card dealt, as before.
- **Wait with a group moves the whole group.** The Wait button lists a group once ("Goblin and 2 more"); swapping with it gives the whole group the character's card.
- **The first turn follows the cards.** When a fight starts, everyone draws first. The foes with a card before the first PC's act. If the PC whose order started the fight has the first PC card, the order is played as usual. Otherwise it is not played that turn: the turn says whose card comes first, and that PC gets the next turn. The PC who started the fight keeps their turn and acts on their own card later in the round.

**Why:** The book (p. 41) lets the GM draw one card for a group of NPCs, which keeps rounds short with many weak foes, and its Wait rule moves the group as one. A plain code rule (same label, no name) needs no extra AI call and can't drift between turns (golden rule 7). Book p. 41 also has everyone act in card order from the first round; the only start-of-fight exception in the book is surprise (#178). This rules out the GM grouping foes by an AI call each round, and playing the starting order out of turn.

**Status:** proposed

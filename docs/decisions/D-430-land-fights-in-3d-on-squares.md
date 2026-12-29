# D-430 · Land fights in 3D are played on squares, with a grid that mostly stays hidden

**Date:** 2026-12-29

**For:** Pirate Borg. Dragonbane keeps its square boards and rules (D-120).

**Decided by Andreas (29 December 2026):**

- **The rules use squares.** Code does all the measuring.
- **The grid shows only while a player chooses a move or a target.** This is for land fights. The hex grid of a sea fight never disappears completely.
- **People walk natural paths,** not from square to square.
- **Each fight's grid is turned** to follow the street or deck it is on.
- **Players command their own party only.** They move their heroes and throw their dice. Companions and crew act by themselves, run by code, and follow short orders from the player.

**Recommendations taken while Andreas decides** (easy to change):

- **A square is the rulebook's own size.**
- **A scene of its own.** The map draws towns larger than life (D-405), so a land fight gets a close-up scene of the same spot at true size, as sea fights do (D-403).
- **The grid's place and turn are saved with the board.** The rules know only squares; the turn is for drawing. A square is closed when solid things cover half of it or more.
- **Book rules only:** no bonus for cover or high ground, no roll and no free attack when somebody steps away.
- **Five orders:** attack, hold here, protect me, keep your distance, fall back. An order stands until a new one, costs nothing, and each hero gives at most one a round. Orders and the aims of enemies are the same code. This changes D-146 for these five only: they need no test, and they are followed on the companions' own turn. Any other typed order still follows D-146, including its test for risky ones. A companion who refuses to take part (D-067) still refuses.
- **Code throws for companions and crew,** their defence included, and shows the results (D-412).
- **The AI speaks** at the start, at big moments and at the end.
- **The first fight** is outside the tavern by Nassau's harbour: one hero and two of the crew against three weak pirates.

**Nothing is built until Andreas says so.** Code for square boards in Pirate Borg, enemy aims and crew who fight along is in the history at `7eb18b3e` (decisions 236, 239, 241, 254, 296 and 310 there). D-398 lets it come back only when Andreas asks. Its 3D view was made in Godot and is not to be reused (D-402).

**Why:** squares show at a glance how far someone can go and who is in reach, are easy to tap, and are how the rulebook counts movement. Turning the grid fits it to streets that don't run straight north. Free movement measured in feet was considered: it looks more natural, but makes reach hard to judge. Commanding only one's own party keeps large fights quick. This rules out a grid that is always drawn, one fixed grid for a whole town, and players moving companions and crew step by step.

**Status:** superseded by D-432

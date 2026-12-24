# D-310 · Foes follow simple aims on a fight board

**Date:** 2026-12-24

**Builds on:** D-236 (aims in code), D-271 (whom a foe strikes) and D-198 (breaking points). Issue #917. For `d20_dr`. Dragonbane is unchanged until the first polished version is done (D-262).

**Decision:** Each foe on a board has one aim, which decides where it stands. D-271 still decides whom it strikes from there.
- **Close in:** as before. The aim of most foes.
- **Keep its distance:** it stays half a round's walk from every hero where it can still shoot, and backs away when one comes near. A hero who chases it always catches it. The aim of a foe whose first listed attack is a shot.
- **Hold:** it goes at most two squares from its spot to strike. Once hurt by a player character, with nobody it can strike from there, it closes in for the rest of the fight, so it can't be shot down for free.
- **Protect:** the same, about its side's leader instead of a spot. When a side has a leader, the nearest foe who would otherwise close in does this, one a fight. When the leader falls, runs or gives up, it goes back to what its weapon says.
- **Run:** a foe who loses heart and flees runs instead of vanishing. The hero has one turn to stop it. It is gone at the end of that turn unless a hero stands beside it, and a foe with a hero still beside it after running fights back. It doesn't stop to treat its wounds (D-283). When every foe left is running, all get away at once and the fight is over, so no fight gets longer.

A setting may name the first four with `aim` on a foe row. A foe's `purpose` is a free line for the narrator, so code does not read an aim out of it.

Breaking points (`breaks`, D-198) now work in `d20_dr` too, on and off a board. A foe that has one doesn't test the book's morale.

No dice and no model call. Of two squares as good, the foe takes the nearer. The aims are kept on the fight, so they end with it.

**How we read it** (easy to change): half a round's walk, two squares, one guard, and one turn to stop a runner.

**Why:** foes only ever walked straight at someone. This rules out a model picking squares, and foes that can't be caught.

**Status:** accepted

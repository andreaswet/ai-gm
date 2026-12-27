# D-259 · The 3D fight is a page of its own: Godot draws, the page holds the words

**Date:** 2026-12-24

**Builds on:** D-236 (the 3D view only draws), D-253 (presses are settled at once), D-254 (the fight as data).

**Decision:**
- **A page of its own,** `/campaigns/<name>/fight/3d`, opened from the Board on the Play page and closed with "Back to the story". It works on the same saved game, so a player can change between the two at any point of a fight.
- **Godot fills the window and only draws.** Every word and every button is HTML from the server, on panels at the edges. So the text, the look, the keyboard and screen readers work as on every other page, and Godot needs no fonts and no rules.
- **A click on the board is a press of a button that is on the page.** The page sends the same form a click on that button would, and code accepts or refuses it. There is no other way in. The one new press is `walk_to`, with a square as its option: a click on the ground. It is allowed when the panel's own button for moving away is, and the ruleset checks the square.
- **The answer to a press is the next page,** with everything that happened since the turn the player saw. The view acts that out, and only then the new page takes the old one's place. A press sent twice plays once, as on the Play page.
- **A turn that waits for the player's choice shows what it has done so far.** Its blows are in the fight data although nothing is saved yet, so the player sees their own blow land before they pick a parry. Meanwhile no square is in reach and nobody can be aimed at.
- **The low, close shot** is for a blow that fells its target or takes at least half of all its health. It shows the die, the damage and the target's health, and can be skipped, as can the whole round.
- **`end` is a fourth group of buttons:** the one that ends the turn. The ruleset names it, and the action bar keeps it in sight.
- **The bar shows six buttons at most, folds counted.** When there are more, what ends the turn stays, each other kind gets one fold, and the attacks take what room is left. "Walk to a square" goes with the moves.
- **Reach is given in the map's unit,** with what is left after the walk, so the page does no sums.
- **The Godot project lies in `fight3d/`,** and `fight3d/build.py` builds it with a fixed Godot version, checked by fingerprint. The result, about 10 MB, is never committed. CI builds it for the browser tests, and the Dockerfile builds it for the app. A server without it shows the flat board only, which is also what a phone or a browser without WebGL 2 gets.
- **Looks are found by name:** the setting's model for the thing, the setting's general one for its kind, the shared ones, then a plain shape. So far there are plain shapes only.
- **`/fight3d/test`** plays a made-up fight of 20 figures over and over and shows frames, draws and triangles, for D-236's gate.

**Why:** Drawing the panels in Godot would mean a second copy of every button, reason and rules word, with no keyboard or screen reader support. Letting the view call the rules in a way of its own would need its own checks. Committing the built files would add 10 MB to the public repo with each change, and nobody could review them. This rules out all three.

**Status:** accepted, changed by D-265 (a phone can open it too); amended by D-393 (not a browser project anymore) and D-394 (the pages are rebuilt in Godot); the page and the view superseded by D-398, the walk press stays

# D-254 · A fight on a board is sent as data: the map, the acts, the ways and the chances

**Date:** 2026-12-24

**Builds on:** D-236 (the 3D view only draws; chances come from the rules), D-253 (a press is a turn of its own), D-208 (hidden foes).

**Decision:**
- **One request gives a view all it needs:** `GET /campaigns/<name>/fight`. It holds the map with its names, the figures, who acts now, the squares they can walk to with the way to each, the chance to hit each target with its reasons, and what happened. `since` asks for everything after a turn; without it the last turn is given. `actor` picks the hero where the rules leave the order to the player.
- **What happened is written down as acts,** in order: moved along a path, climbed, attacked (hit or missed, and the damage), hurt by something else, fell, rose, joined, left, and any lasting change to the board, such as an opened door or, once #904 adds them, a broken object. The list of kinds is in `core/acts.py`. Core reads walks, falls and lost HP from the difference between two looks at the fight, so a new rule that moves or hurts someone needs no code of its own. The ruleset only says who attacked whom, and what lying on the ground means.
- **Acts are saved with the turn's result,** apart for the foes who went first, the hero's own action, what every turn brings (a poison, a death roll) and the rest of the round. A push, luck or a critical pick writes the hero's own part again. So they read the same later, and a replay makes them again.
- **The chance is the one the roll uses.** The ruleset plays the press on throwaway dice and reads the numbers of that very roll, as the button's roll preview does (D-165). It is the chance of the attack roll. What a target may still do about a hit, such as a parry in Dragonbane, is not in it.
- **Throwaway dice show 1** in Dragonbane (for the first 20 rolls, since a tied opposed roll is made again), which passes any roll that comes first, such as keeping one's feet, so the attack's own roll is always the one shown.
- **Facing is only drawn.** Neither book has a facing rule, so nothing is stored: a figure at rest faces the nearest foe on their feet.
- **Whoever the party hasn't noticed is left out** of the figures and the acts, and the map leaves out the start squares. A foe that springs out joins as an act.

**Why:** The view must be able to act out a round and show a player their options without deciding anything (golden rules 1, 4 and 7). Reading acts out of the summaries or the finished state would lose the order and the paths; computing chances in the view would copy the rules. This rules out both, and a facing kept in the saved game.

**Status:** accepted; amended by D-398 (only the page uses it)

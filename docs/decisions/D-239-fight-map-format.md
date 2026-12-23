# D-239 · Fight map format: levels, floors, edges, and what a name counts as

**Date:** 2026-12-23

**Builds on:** D-236 (saved fight maps hold names, not looks), D-120 (the text grid). The format itself is described at the top of `aigm/core/board.py`.

**Decision:**
- **Everything new is optional.** A board without heights, floors, edges, links or objects is saved and loaded exactly as before, and plays the same.
- **A level is half a square's side**, in every game. Two levels are one square of distance, and a person is two levels tall. So core needs no meters or feet to work out sight and distance.
- **The lowest floor is floor 0.** On a ship that is the hold, and the deck is floor 1. A square there keeps its old name (`D8`) and its old saved form `[3, 7]`. One floor up it is `D8/1`, saved as `[3, 7, 1]`. After column Z come AA to AN.
- **`counts_as` joins names to rules.** The pack may use any name (`beached_boat`) and says which known kind it counts as (`half_wall`). A name without an entry counts as itself. Rulesets know a short list of kinds: `wall`, `half_wall`, `window`, `door`, `rail`, `tree`, `bush`, and grounds such as `rough` and `water`. A new place or setting needs no new code.
- **The ruleset hands core a table (`Ways`)** of what the kinds do: what stops a walk, how tall it is, what it costs to pass. Core holds no such list itself (golden rule 2).
- **Walking** goes up or down one level a step. More needs stairs, a ladder or a slope, until climbing with a roll is built.
- **Sight** runs from head to head. What reaches the line blocks it. What reaches one level below it, or the line down to the target's feet, hides part of the target. On level ground a half wall anywhere between two gives partial cover; from high up only one near the target does. Someone at a floor's edge can see down over it.
- **Next to each other through a wall is out of reach.** It counts as two squares, and no blow passes a wall.
- **Closing in to strike takes the fewest squares** to a place the weapon reaches from, so a long weapon stops two squares away. Heroes and foes do the same.
- **The ruleset names the squares a character can still reach**, for the play page. The page no longer works them out.

**Why:** Andreas chose D-236's plan. This fixes the details that saved games and packs will depend on, so later work (the map maker, lasting places, the 3D view) can't drift from them. It rules out looks in a saved map, rules lists in core, and a level size that differs per game.

**Status:** accepted

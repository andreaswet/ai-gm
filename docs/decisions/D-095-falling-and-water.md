# D-095 · d20 falling and water

**Date:** 2026-12-09

**Builds on:** D-057 (harm outside fights), D-094 (GM-called hazards).

**Decision:**
- A fall is a GM call: the AI as GM gives the height in meters as the scene describes it, a
  fact of the scene and not a rule number. Code gives one die per full step of the pack's
  height, rolls the pack's skill to halve the dice (rounded up), ignores armor and applies
  the usual 0 HP rules. It works in and out of fights.
- Water is a GM call too: who goes in, under or out. Code keeps `in_water` on the sheet. In
  water a character moves half as far, can't shoot or throw, and attacks in melee with a
  bane. A foe in water doesn't shoot.
- Afloat, code rolls the pack's swim skill each stretch that passes, and each turn (each round
  in a fight) in the pack's heavy armor, with a bane; a failure goes under. Under water, code
  rolls the HP attribute each turn to hold breath; once that fails the character takes the
  pack's drowning dice each turn until the GM says they are out. At 0 HP while drowning only
  failed death rolls count.
- Abilities (D-093): a `fall` ability spends WP to take one die off per WP, as many as
  the dice and the WP allow, after the skill roll; a `water` ability gives a boon to stay
  afloat and keeps full movement in water.
- The fixed `[hazards]` sources stay for other harm, such as traps.

**Why:** Golden rules 1 and 7: the GM judges the scene, code rolls and keeps the state.

**Status:** accepted

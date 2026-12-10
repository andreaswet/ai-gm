# D-096 · d20 food, cold and sleep

**Date:** 2026-12-09

**Builds on:** D-057 (the clock and rests), D-094 (no healing while ill).

**Decision:**
- These rules apply to the player characters and their companions, on the game clock.
- **Food:** at each new day code checks that each of them ate during the day just ended: a
  meal service bought that day, or else one of the pack's food items, which code uses up.
  Without food they are famished: the pack's damage each day, no healing in rests, and at
  0 HP no death rolls but death a day later. A famished character who has food eats it at
  once.
- **Cold:** the AI as GM calls bitter cold without enough shelter (or extreme cold), and
  says when they are warm again. Code rolls the pack's skill each shift (each stretch when
  extreme), with a bane without the pack's blanket and a boon with its fur. A failure costs
  the pack's HP and WP dice and stops healing until they are warm. At 0 HP they die at the
  next roll.
- **Sleep:** a shift rest without armor is sleep. Past the pack's number of shifts awake,
  WP and conditions don't heal and each further shift costs the pack's WP dice; at 0 WP
  they collapse and sleep a shift that can't be broken. A shift rest in armor still rests,
  but isn't sleep. Characters from before this rule count from their last shift rest.

**Why:** Golden rule 7: the clock and the inventory are code, so code keeps these needs.

**Status:** accepted

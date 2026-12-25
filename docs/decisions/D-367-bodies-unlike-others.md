# D-367 · Skills and bodies that change what someone is

**Date:** 2026-12-25

**Builds on:** D-122 (class features), D-363 (conditions that hurt), D-365 (tests about a subject). For issue #1163, the last of five on class skills that were only text.

**Decision:** A `d20_dr` pack gives these their numbers, and code applies them.

- **What a skill adds** goes on the sheet when it is taken: abilities the first time, max HP every time. For a new hero it counts from the start, so a raised Toughness also raises the first HP.
- **Someone who can't get ill** never gets the conditions the pack names. Damage that comes with one still hurts. Taking the skill ends such a condition at once.
- **A shell** takes its own dice off each hit that armor would lessen, on top of any armor. Guns ignore both.
- **A deadly bite** happens once in so many hits. Whoever still has the condition when its rounds are over dies, whatever HP they have left. A cure in time saves them, and a second bite puts nothing off.
- **Night and sun.** Some walk further in a fight from dusk to dawn, which code reads from the clock. Code can't tell whether someone stands in the sun, so the game master says that a test is about it, and code adds the number.
- **Whoever kills the haunted dies too,** if a blow in a fight did it. A slower death, such as bleeding, has no killer.
- **A death no roll explains has a card of its own,** with the cause: someone who still had HP would otherwise just lie dead.

**What stays text on purpose,** because no rule in the game depends on it: seeing in the dark (nothing gets harder in the dark), swimming, climbing, flying and hiding well (the game master sets a test's difficulty by them), body parts that still obey when cut off, and a spirit that must find a new host.

**Why:** Golden rules 1 and 7: rules are resolved in code, and code keeps the numbers. This rules out asking the model who falls ill or dies.

**Status:** accepted

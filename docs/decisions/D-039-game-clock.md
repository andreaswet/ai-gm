# D-039 · Game clock: core counts, the ruleset names the units

**Date:** 2026-12-07

**Decision:**
- **Core keeps game time as one whole number** (`GameState.clock`), counted in the ruleset's smallest unit. It is saved with the state and starts at 0.
- **The ruleset names the units.** `Ruleset.clock_units()` lists them smallest first, each with its length in the smallest unit; the first has length 1 and each is a whole number of the one before. A ruleset with no clock returns an empty list, and the play page then shows no time.
- **Only a ruleset moves the clock,** with the delta `add` on the reserved target `@clock` (path `""`, a positive whole number). Core refuses every other clock delta, so the extractor can't change the time. Because it is an ordinary recorded delta, time survives reopening and replay like any other state.
- **The play page shows the two largest units,** each counted from 1, such as "Day 1, shift 2".
- **d20:** a round is 10 seconds, 90 rounds make a stretch, 24 stretches a shift and 4 shifts a day (D-035). Each turn in which the player fights at least one foe adds one round. Nothing else moves the clock yet; rests and hazards will.

**Why:** D-035 needs a clock for rests, hazards and day-based effects, and golden rule 7 says code keeps game state. A single count with ruleset-given units keeps the engine rules-agnostic (golden rule 2) and makes rollover plain arithmetic. This rules out the AI telling the time, a clock with fixed unit names in core, and time moving on turns where no rule says so.

**Status:** superseded by D-057

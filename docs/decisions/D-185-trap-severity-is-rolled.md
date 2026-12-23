# D-185 · A task trap's severity can be rolled

**Date:** 2026-12-17

**Amends:** D-183 (a failed task try can spring a trap).

**Decision:** A task trap's `damage` may be a severity table instead of fixed dice: rows with `up_to`, `name` and `dice`. When the trap springs, code rolls a die as big as the last row's `up_to` with the turn's seeded dice, takes the first row at or above the roll, and the trap deals that row's dice. When the trap hits, the row's name is added to the line the narrator and player see. The table lives in the private setting pack.

**Why:** Andreas asked on 2026-12-17 that a D6 decide how bad a trap is, as the solo rules do for harm of unknown size, instead of a fixed choice per trap. Golden rules 1 and 3: the severity is rolled by code with seeded dice, never picked by the AI. Kept on the task trap only, the smallest change that does it.

**Status:** accepted

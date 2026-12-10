# D-113 · Monster curses, foes that come back, and weak spots high up

**Date:** 2026-12-10

**Builds on:** D-054, D-081 (curses), D-101 (Dispel), D-107.

**Decision:**
- **Curses use the magic mishap format.** A `curse` row lists its own `curses`, and code rolls one. Each is a mishap row: `curse`, `blind` (the victim fights as in darkness while it lasts), `animal` or `older`. A curse's die can be rolled each `shift` instead of each morning. Dispel lifts a monster's curse as if it were a level 1 spell, unless the curse is `lasting`.
- **Foes that come back.** A sheet with `returns = true` (a ghost) is banished for a shift when beaten to 0 HP. It never dies of wounds, and the GM isn't asked whether it lives. It then comes back at full HP, and the GM brings it back where it haunts. The GM's `lay_to_rest` call ends it for good, after Purge or once what binds it is settled.
- **Weak spots high up.** A sheet with `high_spot = [dice, sides]` can be climbed. Climbing on is an action: a roll of the falling skill with a bane. Each turn after that, a roll of the same skill (not an action) keeps the climber on. A failure means falling off and taking the sheet's dice, with no armor. Blows from up there deal double damage. So does a shot the GM marks `from_above`, which also has a bane.

**Why:** These finish the bestiary's special rules for the demon, ghost and giant. They reuse the curse, Dispel and falling code that already exists (golden rule 8), with every number in the pack (rule 5).

**Status:** accepted

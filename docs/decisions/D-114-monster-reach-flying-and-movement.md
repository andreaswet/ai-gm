# D-114 · Monster reach, flying and moving after an attack

**Date:** 2026-12-10

**Builds on:** D-054, D-056, D-107.

**Decision:**
- **Long reach.** A monster row can give `reach` in meters. A monster with such a row closes in only to that reach and attacks from there. At that distance its table is rolled again until a row reaches, as with weapon rows.
- **Flying and swimming.** A sheet's `fly` is the meters it flies in a turn, used instead of `movement`. Taking off and landing are free. A sheet with `swim = true` isn't slowed in water and fights there without a bane.
- **In the air.** A sheet with `airborne = true` (it needs `fly`) stays in the air. Heroes reach it only with a shot or a long weapon.
- **Moving after the attack.** After its attack, an airborne monster flies off with the movement it has left. A monster that used a long-reach row backs off to that reach. A row that holds or carries its victim keeps the monster close.
- **Size.** A sheet's `size` is already copied onto the foe and shown to the narrator. Narrow gaps and blocking stay the AI's call (as in the rulebook-vs-code sheet's ch4 rows), so there is no blocking code.

**Why:** This finishes how monsters reach and move (rulebook ch7, how monsters work). Foes keep one distance to the party (D-056), so moving after an attack is a change of that distance. All numbers stay in the pack (golden rule 5).

**Status:** accepted

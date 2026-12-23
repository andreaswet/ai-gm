# D-158 · Companions follow the party by code

**Date:** 2026-12-16

**Amends:** D-021 (who comes along on a move).

**Decision:** On a move, every companion who was present (anyone flagged as a companion, including a befriended animal or summoned helper) comes along because code says so, whatever the extractor's `came_along` lists. A companion stays behind only when the same report lists them in `left` or `parts`, or when they are dead or down (the ruleset reports no health left). `came_along` still decides for everyone who is not a companion. When a companion is away from the party anyway, the people brief says so in one line, with where they were last seen.

**Why:** A play-test reproduction (#319) had the extractor leave `came_along` empty, so a companion stayed behind while still flagged as travelling with the party. Golden rule 7: who travels with the party is state, kept by code. Rules out: another prompt line asking the model to remember companions.

**Status:** accepted

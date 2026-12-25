# D-356 · A rumor can be the talk of one town

**Date:** 2026-12-25

**Builds on:** D-127 (rumors come out a few at a time), D-350.

**Decision:** a setting pack's `[[rumors]]` may have `told_in`, the ID of a place. Such a rumor is told only there, or anywhere inside it.
- **A place's own rumors come before the shared ones,** one at a time, in the pack's order. When they are all told, or their sites already found, the shared ones go on.
- **They take no turn in the shuffled order,** so they work in a campaign that began before the pack had them, as long as it has any rumors at all.
- **Rumors told in order (D-156) can't have it,** because one of those is only told when the one before is done.

**Why:** all rumors shared one shuffled list. With a second town in the pack, its first visit would mostly bring talk of the first island, and its own rumors would come out somewhere else months later. This rules out sorting rumors by distance, which needs numbers that nobody can see the reason for.

**Status:** accepted

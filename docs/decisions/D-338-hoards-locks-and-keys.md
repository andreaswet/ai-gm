# D-338 · Hoards, locks and keys

**Date:** 2026-12-24

**Builds on:** D-087 (items at a place), D-145 (hard tasks), D-127 (gated places). For issue #1088.

**Decision:**
- **A pack may give an amount as dice,** such as `"3d6 x 100"`. Code rolls it once, from the campaign's seed, when the campaign begins or when a grown pack brings the place in. From then on it is a plain number.
- **A lock is a hard task that opens on something.** What a task `opens` is known only to code. It lies at the place once the task is done, so it can be taken once and never before.
- **A key does the task at once.** Whoever has the task's `key`, or a companion who has it with them, needs no roll, time or cost, only to be able to act. The key isn't used up. A task with `blocks` and a key is a locked door.
- **Everything else stays as it was.** Taking, carrying and spending go through the items code already keeps.

**Why:** a hoard that stood only in a place's notes couldn't be taken, because code refuses coins that lie nowhere; as open items it could be taken through a locked door.

**Not in it:** prices for one-off things. Their worth stands in their name, and the buyer in the story pays it.

**Status:** accepted

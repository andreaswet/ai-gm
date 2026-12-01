# D-018 · Narrator input report is stored beside the event, not in it

**Date:** 2026-12-01

**Decision:** Each turn records a `NarratorInput` (`aigm.core.events`): an estimated size per section of the narrator's prompt (instructions, player input, scene, rules result, entities, retrieved events, open threads) and what the narrator saw (location, entities in the scene, retrieved event turns and entities, open threads, display names). Sizes are estimated as characters ÷ 4, rounded up (`estimate_tokens`); "instructions" is everything in the rendered prompt that is not a slot value. It is saved by `MemoryStore.save_turn(..., narrator_input=...)` in a nullable `events.narrator_input` column (schema v4). It is **not** a field of `Event`, and `replay` does not compare it. Turns saved before v4 have `NULL` and the UI says no breakdown was recorded. Campaign totals come from the existing `events.tokens` and `events.cost` columns.
**Why:** The report depends on what retrieval returned, which depends on the memory store. Replay runs against a scratch store, so putting the report in the replay record would make replays of real campaigns disagree with the original (D-008). Keeping it beside the event lets the human inspect a turn without changing replay.
**Status:** proposed

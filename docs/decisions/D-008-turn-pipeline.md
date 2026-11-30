# D-008 · Turn pipeline: validation, persistence, replay and prompt slots

**Date:** 2026-11-30

**Decision:**
- `aigm.pipeline.TurnPipeline.run(player_input, state, seed)` runs intent → resolve → apply → retrieve → narrate → extract, and only then writes to memory: changed entities first, then the event. A failed model call or a bad ruleset delta leaves memory and the caller's state unchanged.
- Every delta, from the ruleset or the extractor, passes `ruleset.validate_delta` against the current state and then `apply_delta` before it changes state. Entities are saved from the resulting state only, never from model output. A bad ruleset delta aborts the turn (`TurnError`); a bad extractor delta is dropped, logged and returned in `TurnResult.dropped`.
- The extractor may only propose `create` deltas (new entities, new attributes). It cannot overwrite or remove facts, so it cannot change mechanical state such as hp.
- Intent output that is not usable JSON, or an action the ruleset cannot resolve (`KeyError`/`ValueError`/`TypeError` from `resolve`), makes the turn freeform: no rolls, no resolution.
- `Event` records `llm_calls` (role, text, usage of each model call) and `extracted` (applied extractor deltas). Memory schema v2 stores both. `aigm.pipeline.replay` re-runs a stored turn from the state before it, its seed and its logged model output, and must produce the same event and state.
- `turn_seed(campaign_seed, turn)` derives a turn's seed with SHA-256, so seeds are stable across Python runs and fit SQLite's signed integer.
- Prompts are injected as `TurnPrompts` of `PromptTemplate(system, user)` rendered with `string.Template`. Slots: intent `$player_input $actor $scene $action_schema`; narrator `$player_input $scene $brief $memory`; extractor `$narration $scene $entities`. Loading them from `prompts/` is issue #5.
- Removed entities stay in memory for now; `MemoryStore` has no delete.

**Why:** Golden rules 3 and 4. LLM text cannot be reproduced from a seed, so it is logged. Writing at the end of the turn keeps the store and the in-memory state in agreement when something fails mid-turn. Restricting the extractor to `create` keeps rulesets from having to tell narrated facts apart from mechanical changes.
**Status:** proposed

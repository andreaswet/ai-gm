# D-010 · Intent sees entity names; unknown IDs are intent failures

**Date:** 2026-11-30

**Decision:**
- The intent prompt (`prompts/intent.v2.md`) gets an `$entities` slot: a JSON list of the entities the player may refer to, each with its `id`, `kind` and its text-valued attributes (name, description...). Numeric and nested attributes such as stats are left out. The core can't know a ruleset's fields, so "text-valued" is the rule that keeps it rules-agnostic. The prompt tells the model to use exact IDs from that list.
- The list holds the present entities and the location first, then entities retrieved from memory for the player's input (`memory.retrieve(scene, player_input, retrieve_k)` before the intent call). Only entities in the current `GameState` are listed, because only those can be resolved.
- `TurnPrompts.load()` takes a revision per role (`intent=2, narrator=1, extractor=1` by default) instead of one version for all three. This replaces "`TurnPrompts.load(version)` loads all three" in D-008. `intent.v1.md` stays unchanged.
- An action whose actor is not an entity, or that `ruleset.resolve` rejects (`KeyError`, almost always an unknown entity ID; `ValueError`/`TypeError`), is an **intent failure**: logged at WARNING with "intent failure" and the reason, and returned in `TurnResult.intent_error`. The turn does not crash; it is narrated with no mechanics, no rolls and no resolution, like a freeform turn. Output the model itself marks `freeform`, or that is not JSON, is not counted as an intent failure.
- There is no retry of the intent call yet. If failures are common in play, a later decision can add one retry with the error fed back.

**Why:** Without names the model guessed target IDs ("guard" instead of `npc`), the ruleset raised `KeyError` and the attack quietly became freeform. Listing IDs with names fixes the cause; reporting `intent_error` makes the remaining failures visible to the CLI and tests instead of silent. It rules out sending full entity stats to the intent model and core code that knows which action params are entity IDs.
**Status:** proposed

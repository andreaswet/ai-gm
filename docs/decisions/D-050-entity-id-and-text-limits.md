# D-050 · Limits on new entity IDs and saved text

**Date:** 2026-12-08

**Decision:**
- **New entity IDs** must be 1 to 64 characters: lowercase letters, digits, `_` or `-`, starting with a letter or digit (`ENTITY_ID` in `src/aigm/core/delta.py`). A whole-entity `create` with any other ID raises `DeltaError`, so an extracted one is dropped. IDs starting with `@` stay reserved (D-019).
- **Text in an entity delta** (every string in its value, including attribute names, and its path) is at most 2,000 characters (`MAX_TEXT`). Longer text raises `DeltaError`.
- **Values** nest lists and dicts at most 20 levels deep (`MAX_VALUE_DEPTH`, #193).
- These checks run in `apply_delta` on new deltas only. Saved state and recorded deltas are not rechecked (`apply_recorded_delta`), so older campaigns with other IDs still load and their entities can still change.

**Why:** Everything the extractor saves goes back into every later prompt. An ID or value holding line breaks and instructions would be a lasting prompt injection, and one oversized value would make every later turn cost more. The 60-word cap on place descriptions counts words, so one very long "word" got through. A code rule, not a prompt sentence, keeps this out (golden rule 7). Andreas approved the limits on 2026-12-08 (#195). This rules out free-text IDs, such as names used directly as IDs.

**Status:** accepted

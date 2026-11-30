# D-006 · Campaign memory retrieval

**Date:** 2026-11-30

**Decision:** Use SQLite's `user_version` for per-campaign migrations and one FTS5 index for event narration and entity names and descriptions. Apply `k` to the combined ranked search results. Return scene entities and open threads independently of the search limit. Persist core events and entities with memory-specific metadata, and index the text in an entity’s `name` and `description` attributes.
**Why:** A shared index ranks both record types together, while scene context and unresolved hooks stay available even for empty queries.
**Status:** accepted

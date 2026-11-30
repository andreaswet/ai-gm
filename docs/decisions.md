# Decisions log

Newest at the bottom. Format: number, date, decision, why, status. Don't delete entries — supersede them.

### D-001 · 2026-11-30 · Rules-agnostic engine with ruleset plug-ins
**Decision:** Game mechanics live in `src/aigm/rulesets/<id>/` behind the `Ruleset` protocol. Core never imports a specific ruleset.
**Why:** Swap game systems without touching the engine; keep copyrighted systems out of the shared code.
**Status:** accepted

### D-002 · 2026-11-30 · Python 3.12+, SQLite, pytest, ruff
**Decision:** Engine in Python; campaign memory in SQLite (FTS5 for search).
**Why:** Both agents are strong in Python; SQLite needs no server and one file per campaign is easy to back up.
**Status:** proposed — confirm in planning project

### D-003 · 2026-11-30 · LLM never decides outcomes
**Decision:** Pipeline order is intent → resolve (code) → narrate → extract. Narrator output cannot change state directly.
**Why:** Faithful rules and replayable turns.
**Status:** accepted

### D-004 · 2026-11-30 · Reference ruleset `simple_d6`
**Decision:** Ship a tiny original d6 ruleset to prove the contract and drive tests.
**Why:** Gives both agents something real to build against before choosing a full system.
**Status:** accepted

### D-005 · 2026-11-30 · Campaign memory retrieval
**Decision:** Use SQLite's `user_version` for per-campaign migrations and one FTS5 index for event narration and entity descriptions. Apply `k` to the combined ranked search results. Return scene entities and open threads independently of the search limit.
**Why:** A shared index ranks both record types together, while scene context and unresolved hooks stay available even for empty queries.
**Status:** implemented for issue #2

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

### D-007 · 2026-11-30 · LLM token pricing and truncated responses
**Decision:** Live providers take caller-supplied USD rates per million input and output tokens. Usage combines vendor token counts with the supplied standard rates to estimate cost. Cache reads and writes count as input tokens at the base input rate. Both adapters raise `CompletionError` with reported usage when a text or JSON response is truncated.
**Why:** The engine can select arbitrary models without maintaining a vendor price catalogue. Base rates give comparable per-turn estimates even when vendors charge different rates for cache reads and writes. Treating truncation as a failure lets callers account for the attempt and decide whether to retry before using incomplete narration or structured output.
**Status:** proposed

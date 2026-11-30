# D-003 · LLM never decides outcomes

**Date:** 2026-11-30

**Decision:** Pipeline order is intent → resolve (code) → narrate → extract. Narrator output cannot change state directly.
**Why:** Faithful rules and replayable turns.
**Status:** accepted

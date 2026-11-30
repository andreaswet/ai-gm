# D-011 · CLI campaign resume

**Date:** 2026-11-30

**Decision:** A CLI campaign records its ruleset ID, seed, player ID and initial state in the same SQLite file as its turn log. Resume applies the logged resolution and extractor deltas in order without rerunning models or mechanics. Once a campaign is initialized, event writes only accept the next turn and refuse updates to previously committed turns. This prevents stale sessions from overwriting progress. The pipeline commits each completed turn, so `/save` confirms the current progress is on disk.

**Why:** The initial state and committed events are enough to restore play, including scene changes and entity removals. Keeping a single source of truth for turn progression avoids partial saves and keeps the pipeline interface unchanged.

**Status:** proposed

# D-233 · The game runs on Sonnet 5.6

**Date:** 2026-12-23

**Decision:** Supersedes D-013 in part: which models the roles use. The rest of D-013 stands.
- The narrator and the extractor use Claude Sonnet 5.6. So do the people sheets and the prep, which share those models. Play-tests read the same file, `deploy/aigm.toml`, so they move too.
- The intent role stays on Claude Haiku 5.5. It is the newest Haiku; there is no Haiku 5.6.
- The adapter sends no `effort` setting, so each model runs at its own default. For Sonnet 5.6 that is `medium`; for Sonnet 5.5 it was `high`.

**Why:** The human asked to leave the 5.5 models. Sonnet 5.6 has the same list prices as Sonnet 5.5, cache rates included. It also rejects forced tool calls, which the adapter already handles (D-017). `medium` is where Anthropic advises starting on Sonnet 5.6. If play-tests show the extractor missing more than it did on Sonnet 5.5, try a higher effort before changing model.

**Status:** accepted

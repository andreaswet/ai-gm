# D-017 · Anthropic tool choice fallback

**Date:** 2026-12-01

**Decision:** Try forced `respond` tool choice for Anthropic schema requests. If Anthropic rejects forced tool choice, retry once with automatic tool choice and a system instruction to call `respond`. Use automatic tool choice for subsequent schema requests on the same adapter instance. Keep the tool schema and require a completed tool call in both modes.

**Why:** Models such as Sonnet 5.5 reject forced tool choice. Learning from the API rejection lets the same adapter support those models and preserve forced calls on Haiku without a model list or a configuration switch. The rejection does not supply token usage. Accepted responses carry reported usage and estimated cost even when their output is unusable, in line with D-007.

**Status:** proposed

# D-007 · LLM token pricing and truncated responses

**Date:** 2026-11-30

**Decision:** Live providers take caller-supplied USD rates per million input and output tokens. Usage combines vendor token counts with the supplied standard rates to estimate cost. Cache reads and writes count as input tokens at the base input rate. Both adapters raise `CompletionError` with reported usage when a text or JSON response is truncated.
**Why:** The engine can select arbitrary models without maintaining a vendor price catalogue. Base rates give comparable per-turn estimates even when vendors charge different rates for cache reads and writes. Treating truncation as a failure lets callers account for the attempt and decide whether to retry before using incomplete narration or structured output.
**Status:** accepted

# D-013 · Host the web app on Fly.io, with the model config in the repo

**Date:** 2026-11-30

**Decision:** The web app from D-012 runs on Fly.io.
- **Shape:** one always-on machine (`shared-cpu-1x`, 512 MB) in Stockholm (`arn`) with a 1 GB volume at `/data`, all in `fly.toml`. Use only one machine: each Fly volume belongs to one machine, and SQLite has one writer, so a second machine would keep a different set of campaigns. HTTPS is forced and `/healthz` is the health check.
- **Model config in the repo:** `deploy/aigm.toml` holds the model IDs and their prices. It is copied into the image, and `fly.toml` sets `AIGM_CONFIG` to point at it. Model IDs and prices aren't secrets. Changing them is a reviewed commit, not a manual file edit on the volume. API keys and passwords stay in Fly secrets (D-012).
- **Models:** every role uses Anthropic, so one API key is enough. Intent and extractor use Claude Haiku 5.5, and the narrator uses Claude Sonnet 5.5. Prices are recorded in the file.

**Why:** The human chose Fly.io over Render (about $7+/month, Frankfurt) and Railway (no better once #26 handled root-owned volumes): it has a Stockholm region and persistent volumes, deploys from GitHub, and the Free plan's $5 monthly usage credit should cover one small machine and a 1 GB volume. Usage above the credit is charged. This rules out horizontal scaling and auto-stop to zero.
The JSON roles (intent, extractor) use forced tool calls in the Anthropic adapter. Claude Opus 5.5 and Claude Sonnet 5.5 reject forced tool calls, and Claude Haiku 5.5 accepts them. Don't move intent or extractor to those models until the adapter stops forcing a tool. The narrator sends no schema, so any current model works there.

**Status:** accepted

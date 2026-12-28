# D-012 · Web play from a phone, hosted in the cloud

**Date:** 2026-11-30

**Decision:** The game gets a small web interface so the human can play from a phone browser, hosted on a managed platform that redeploys from `main`.
- **One shared game layer.** Campaign loading, replay, turns, rolls and providers live in `aigm.session`. The CLI and the web app are both thin front ends over it, and neither contains game logic.
- **Web stack:** FastAPI + Uvicorn, server-rendered HTML with a small amount of plain JavaScript. No Node, no build step, no front-end framework. Mobile-first layout.
- **Single user, one password.** Login checks the `AIGM_PASSWORD` environment variable with a constant-time comparison and sets a signed, HttpOnly, Secure session cookie (`AIGM_SECRET_KEY`). Every page and API route except login and the health check requires it. Failed logins are rate-limited. The server refuses to start without both variables.
- **Storage:** campaign files live in `AIGM_DATA_DIR` (default `./data`), which in production is a persistent volume. Turns for one campaign are serialized with a lock, since SQLite has one writer.
- **Config:** model IDs and pricing come from the file named by `AIGM_CONFIG` (default `aigm.toml`). API keys only ever come from environment variables or the host's secret store, never from files in the repo.
- **Container:** one `Dockerfile` that runs the web app, plus `/healthz`. Host-specific files are added in a separate task once a host is chosen.

**Why:** The human plays from a phone and doesn't run a terminal. A shared session layer keeps the CLI and web app consistent and keeps rules out of the UI. The password is required because every turn spends API credit.

**Status:** accepted; partly superseded by D-402 (for the new screens: pages made by the server, no front-end tools, one player with one password)

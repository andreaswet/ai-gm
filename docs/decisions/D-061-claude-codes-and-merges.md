# D-061 · Claude writes and merges code, Codex reviews

**Date:** 2026-12-09

**Decision:** Claude Code does all coding. Codex only reviews pull requests (automatically, on every push). Claude merges a PR itself with **Squash and merge** once every line of the merge checklist in `docs/workflow.md` is true; Ravenseat batch PRs keep using a merge commit (D-051). Open `agent:codex` issues and fixes on open Codex PRs move to Claude. Codex PRs opened before this decision still get a Claude review before merging.
**Why:** The human wants merges to happen as soon as a PR is safe, without waiting for them, and one coding agent avoids lane clashes. The merge checklist is unchanged, so a PR is still only merged with green CI and no open review findings. This replaces the human-merges step in D-051 and the two-coding-agent lane split.
**Status:** accepted

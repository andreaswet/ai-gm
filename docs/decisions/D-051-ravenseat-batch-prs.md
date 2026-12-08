# D-051 · Ravenseat runs Claude's queue; its work lands as one PR per batch

**Date:** 2026-12-08

**Decision:**
- **Claude Code may run its work through Ravenseat** (the plugin enabled in `.claude/settings.json`). Ravenseat keeps a task queue, starts one Claude agent per task in its own git worktree, runs our checks on each finished task, and merges passing tasks on the local machine. Codex is not part of Ravenseat and keeps working as today.
- **Nothing reaches `main` without a pull request.** Ravenseat never pushes `main`. A batch of merged tasks goes to GitHub as one draft pull request from a `ravenseat/batch-<date>` branch. CI runs on it, Codex reviews it automatically, and the human merges it with the usual merge checklist.
- **Settings `/ravenseat:setup` must write** in `queue.config.json`:
  - `baseBranch`: `"main"` (local only; never pushed by Ravenseat)
  - `push.mode`: `"owner"` (push only when the human says so)
  - `push.pr`: `"draft"` and `push.allowBranches`: `["ravenseat/batch-*"]`
  - `gates.quick` and `gates.full`: `ruff format --check .`, `ruff check .`, `pytest`
  - Lite mode to start. Say no to the optional GitHub Actions workflow (we already have CI) and to issue comments or closing issues from Ravenseat.
- **The batch PR body lists `Closes #N`** for every issue in the batch and fills in the PR template. Each task in the batch still covers one issue.
- **Merge the batch PR with "Create a merge commit"**, not squash, so the local `main` that Ravenseat keeps can catch up with GitHub's `main` by fast-forward.

**Why:** Ravenseat's default merges on the local machine and pushes straight to `main`. On this private repo GitHub can't block that, so it would skip the Codex review and the green-CI check before merging. Andreas chose to keep those checks and his final say on merges (2026-12-08). The cost is one PR per batch instead of one per issue for Claude's queued work. This rules out pushing `main` from Ravenseat, and its auto-push (`push.mode: "threshold"`).

**Status:** accepted

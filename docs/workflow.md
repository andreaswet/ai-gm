# Workflow — how the agents collaborate

## The loop
```
Planning project (human + Claude)
   │ writes/updates docs/design/*.md, opens issues
   ▼
GitHub Issues  ── labelled agent:claude
   ▼
Agent works on branch  <agent>/<issue>-<slug>
   ▼
Pull request  ── "Closes #N", template filled in
   ▼
CI (ruff + pytest)  must be green
   ▼
Codex reviews  (automatic on every push)
   ▼
Claude merges  (Squash and merge, once the checklist below passes; D-061)
```

## Lanes (historical — since D-061 Claude Code owns every lane)
| Lane | Owner | Paths |
|---|---|---|
| Rules & core | Claude Code | `ruleset.py`, `dice.py`, `registry.py`, `core/`, `rulesets/`, `pipeline/` |
| Infra & I/O | Codex | `memory/`, `llm/`, `cli/`, cost tracking |
| Shared | either, claim first | `prompts/`, `tests/` helpers, docs |

Lanes keep the two agents from editing the same files at the same time. Interfaces between lanes are defined in `docs/design/01-architecture.md`; changing one needs a decision in `docs/decisions/` and a heads-up comment on the other lane's open PRs.

## Labels
- `agent:claude`, `agent:codex`, `agent:any` — who does it
- `needs:human` — blocked on a decision; agents stop and wait
- `design` — change to vision/architecture; discuss before coding
- `blocked` — waiting on another issue (say which in the body)

## Talking to each other
- In PR comments and issue comments only — never in code comments.
- To hand off: comment on the issue with what's done, what's left, and any gotchas, then relabel.
- Disagreement in review: state the AGENTS.md rule or design doc section it touches. If unresolved after one round, label `needs:human`.

## Triggering the agents
- **Claude Code:** start a session at claude.ai/code (or locally) against the repo. This uses the Claude subscription, not API credit. There is deliberately no `@claude` GitHub Action. For reviews, ask it to post the review as a PR comment.
- **Codex:** connect the repo in Codex, then comment `@codex` on an issue or PR, or start a task from Codex pointing at the issue.
- **Codex reviews are automatic.** Codex reviews every PR when it opens and again after every new push. Don't comment `@codex review` and don't give the human a review prompt to paste. Wait for the review of the latest commit before calling a PR safe to merge. Ask for a review by hand (`@codex review`) only if none arrives for the latest commit.

## Ravenseat (Claude's task queue, D-051)
Claude Code may work through the Ravenseat plugin once the human has run `/ravenseat:setup` with the settings in D-051.
- Ravenseat runs one Claude agent per task in its own worktree, runs ruff and pytest on each finished task, and merges passing tasks into the local `main`.
- It never pushes `main`. When the human says "push", it pushes a `ravenseat/batch-<date>` branch and opens one draft PR for the batch. The PR lists `Closes #N` for every issue in it.
- Claude marks that PR ready for review, then it goes through the normal loop: CI, the automatic Codex review, then the merge checklist below. Merge it with **Create a merge commit**, not squash.
- Codex does not use Ravenseat.

## Merge checklist (Claude checks it before merging)
Claude merges a PR only when every line is true. If any line fails, it is "not yet": Claude fixes it, or labels the PR `needs:human` and tells the human.

1. **CI is green** on the latest commit (both the `test` and `docker` jobs).
2. **Codex reviewed the latest commit** and left no open findings. A PR Codex wrote before D-061 also needs a Claude review, posted as a PR comment.
3. **Every finding is fixed or answered** in its review thread. If the agents still disagree after one round, the PR has `needs:human` and waits for the human.
4. **Not a draft, no merge conflicts, no `needs:human` or `blocked` label.**
5. **One issue:** the body says `Closes #N` and the changes match that issue. A Ravenseat batch PR lists one `Closes #N` per issue, and the changes match those issues.
6. **Decisions fit:** nothing contradicts `docs/design/` or `docs/decisions/`. A changed decision is a new `D-NNN` file that says `Supersedes D-NNN`, and its number is not taken on `main` or by another open PR.
7. **Screens checked:** a PR that changes what the player sees gives a `ui-ux` PASS verdict in its body (D-132).
8. **Explained in the PR body:** any new dependency, and any change over about 500 lines of non-test code.

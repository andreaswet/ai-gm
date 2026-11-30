# Workflow — how the agents collaborate

## The loop
```
Planning project (human + Claude)
   │ writes/updates docs/design/*.md, opens issues
   ▼
GitHub Issues  ── labelled agent:claude / agent:codex
   ▼
Agent works on branch  <agent>/<issue>-<slug>
   ▼
Pull request  ── "Closes #N", template filled in
   ▼
CI (ruff + pytest)  must be green
   ▼
Other agent reviews  (Codex: automatic / @codex review;  Claude: requested in Claude Code)
   ▼
Human merges
```

## Lanes (initial split — change it with a decision in docs/decisions/)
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

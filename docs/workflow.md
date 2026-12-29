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
Reviewer critiques new work once, the same agent fixes   (D-435)
   ▼
Pull request  ── "Closes #N", template filled in
   ▼
CI (ruff + pytest + review)  must be green
   ▼
Codex reviews  (automatic on every push)
   ▼
Claude merges  (Squash and merge, once the checklist below passes; D-061)
```

## Lanes (historical — since D-061 Claude Code owns every lane)
| Lane | Owner | Paths |
|---|---|---|
| Rules & core | Claude Code | `ruleset.py`, `dice.py`, `registry.py`, `core/`, `rulesets/`, `pipeline/`, `games/` |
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

## The reviewer (D-435)
The `reviewer` agent (`.claude/agents/reviewer.md`) is there for work where a fresh pair of eyes pays off. Codex still reviews every PR.

| Work | Who checks it |
|---|---|
| New models, places, rules and code. Finished pictures, videos and maps of them count too | One full review, before Andreas sees it as finished |
| Fixes after that review | The reviewer, once, and only what was wrong |
| Small fixes Andreas asked for, document updates, saved versions, drafts marked as drafts | Whoever made it |

A plan or research result gets a review when Andreas asks for one.

1. **Finish and check the work yourself first.** For code: tests and ruff pass, and it is committed.
2. **Start the reviewer.** Give it Andreas's own words, the issue, where the work is (branch and commit, or files), and test output if you have it. For pictures, models and places, also give it his earlier feedback on this and similar work, and the reference photos. Leave out your opinion of the work. If your session doesn't list a `reviewer` agent, start a general-purpose agent and tell it to read and follow `.claude/agents/reviewer.md`.
3. **It comes back to you.** The agent that made the work makes the fixes. The reviewer never does. It is told not to edit, but it can run commands, so check that `git status` and the commit are unchanged after each review.
4. **The reviewer checks the fixes, once.** Send it its findings, what you did about each (or your evidence that a finding is wrong), and the new commit or files. If it passed the work the first time, skip this step.
5. **There is no third round.** Fix what you can of what is left, check it yourself, and list for Andreas what the second check found and what is still wrong. A PR with a known bug, a broken golden rule or a difference from the rulebook still doesn't merge.
6. **Say it.** On a PR, fill in the `Reviewer:` line with one of these. Elsewhere, say in one line whether the work was reviewed and what the reviewer couldn't check.
   - `Reviewer: PASS at <commit>`
   - `Reviewer: checked twice at <commit>, left: <what is still wrong>`. If you fixed it all since, write `left: nothing, I fixed <what the second check found>`.
   - `Reviewer: not needed: <why>`

The `review` check on a PR is red until that line is filled in. The commit is the one the reviewer saw. Fixes for Codex and merges from `main` after it need no new review. New work added to the PR after it does.

## Ravenseat (Claude's task queue, D-051)
Claude Code may work through the Ravenseat plugin once the human has run `/ravenseat:setup` with the settings in D-051.
- Ravenseat runs one Claude agent per task in its own worktree, runs ruff and pytest on each finished task, and merges passing tasks into the local `main`.
- It never pushes `main`. When the human says "push", it pushes a `ravenseat/batch-<date>` branch and opens one draft PR for the batch. The PR lists `Closes #N` for every issue in it.
- Claude marks that PR ready for review, then it goes through the normal loop: CI, the automatic Codex review, then the merge checklist below. Merge it with **Create a merge commit**, not squash.
- The `reviewer` agent (D-435) looks at the whole batch branch before the PR leaves draft, not at each task.
- Codex does not use Ravenseat.

## Merge checklist (Claude checks it before merging)
Claude merges a PR only when every line is true. If any line fails, it is "not yet": Claude fixes it, or labels the PR `needs:human` and tells the human.

1. **CI is green** on the latest commit (every job, `review` included).
2. **Codex reviewed the latest commit** and left no open findings. A PR Codex wrote before D-061 also needs a Claude review, posted as a PR comment.
3. **Every finding is fixed or answered** in its review thread. If the agents still disagree after one round, the PR has `needs:human` and waits for the human.
4. **Not a draft, no merge conflicts, no `needs:human` or `blocked` label.**
5. **One issue:** the body says `Closes #N` and the changes match that issue. A Ravenseat batch PR lists one `Closes #N` per issue, and the changes match those issues.
6. **Decisions fit:** nothing contradicts `docs/design/` or `docs/decisions/`. A changed decision is a new `D-NNN` file that says `Supersedes D-NNN`, and its number is not taken on `main` or by another open PR.
7. **Screens checked:** a PR that changes what the player sees gives a `ui-ux` PASS verdict in its body (D-132).
8. **Reviewed if needed:** the `Reviewer:` line is true for this PR, and nothing it lists as left stops a merge (D-435).
9. **Explained in the PR body:** any new dependency, and any change over about 500 lines of non-test code.

@AGENTS.md

## Claude Code specifics
- Your issues carry the label `agent:claude`. Reviews are requested by the human in a Claude Code session (claude.ai/code). Always post the review as a comment on the PR so Codex can see it.
- Don't write `@claude` in GitHub comments; the GitHub Action for it has been removed to avoid API costs.
- For screen changes, use the `ui-ux` subagent as AGENTS.md says (D-132). It runs on Fable.
- Run the `reviewer` agent when `docs/workflow.md`, "The reviewer", asks for it (D-435). This is a standing request to use that subagent, at most twice per piece of work. Its critique stays in the session; only the `Reviewer:` line goes on the PR.
- When reviewing, check the golden rules in AGENTS.md first (rules in code, core never imports a ruleset, seeded randomness), then correctness and tests.

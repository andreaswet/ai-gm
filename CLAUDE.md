@AGENTS.md

## Claude Code specifics
- Your issues carry the label `agent:claude`. Reviews are requested by the human in a Claude Code session (claude.ai/code). Always post the review as a comment on the PR so Codex can see it.
- Don't write `@claude` in GitHub comments; the GitHub Action for it has been removed to avoid API costs.
- When reviewing, check the golden rules in AGENTS.md first (rules in code, core never imports a ruleset, seeded randomness), then correctness and tests.

@AGENTS.md

## Claude Code specifics
- Your issues carry the label `agent:claude`. Reviews are requested by the human in a Claude Code session (claude.ai/code). Always post the review as a comment on the PR so Codex can see it.
- Don't write `@claude` in GitHub comments; the GitHub Action for it has been removed to avoid API costs.
- For screen changes, use the `ui-ux` subagent as AGENTS.md says (D-132). It runs on Fable.
- When reviewing, check the golden rules in AGENTS.md first (rules in code, core never imports a ruleset, seeded randomness), then correctness and tests.

## Skills get better with use
This covers every skill in `.claude/skills/`. A skill's own "Continuous improvement" section adds to it.
- After every substantial task with a skill, look back: what worked, what failed more than once, what took longest, what a script could do next time, and what Andreas said about the result.
- Put each lesson where it belongs. What is always true goes in the skill, what holds for one setting goes in that setting's file, and what holds for one task stays with that task.
- When a method keeps falling short, try a different one instead of adding more advice.
- Fix a skill's bugs right away. Anything else that changes it for good (a new step, method, limit or look) goes to Andreas first, with the reason and what you tested. Change the skill only after Andreas says yes.
- Test a change on the skill's benchmark or examples, and check that quality, speed and compatibility didn't get worse.
- Keep `SKILL.md` short. Remove what no longer helps and move detail to supporting files.
- One pull request per version, noted in the skill's `CHANGELOG.md` if it has one, so that one revert undoes it.

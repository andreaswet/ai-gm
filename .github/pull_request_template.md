Closes #

## What changed
<!-- 2–4 bullets -->

## Lane check
- [ ] Stayed in my lane (or explained why not below)
- [ ] Core does not import a specific ruleset
- [ ] Randomness goes through `aigm.dice.Dice`
- [ ] No network calls in tests
- [ ] Added a file in `docs/decisions/` if I made a design decision
- [ ] Changed what the player sees: `ui-ux` check says PASS (verdict under "How I tested it", D-132)

## Review
<!-- One of these after "Reviewer:" (D-435, docs/workflow.md):
PASS at <commit>
checked twice at <commit>, left: <what is still wrong, or "nothing, I fixed ...">
not needed: <why> -->
Reviewer:

## Ready to merge
Claude merges using the merge checklist in `docs/workflow.md`. Before asking for review:
- [ ] CI green on the latest commit
- [ ] Nothing contradicts `docs/design/` or `docs/decisions/` (new decision numbers checked against `main` and open PRs)
- [ ] Lane changes, new dependencies or >500 lines of non-test code explained above

## How I tested it

## Notes for the reviewer

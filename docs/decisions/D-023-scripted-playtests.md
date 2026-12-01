# D-023 · Scripted play-tests with real models

**Date:** 2026-12-01

**Decision:**
- **Scenarios** live in `playtests/` as small files. Each one has a name, a ruleset, a player name, a seed and a list of turns. A turn has the player's line and optional **checks** on the scene afterwards. Model-chosen IDs are unpredictable, so checks match words against an entity's ID, `name` or `label`, ignoring case. Examples: the location matches "cellar", someone matching "barmaid" is present, nobody matching "smith" is present, an entity matching "cold anvil" exists.
- **Runner:** a CLI command (`aigm playtest <scenario> [--runs N] [--config FILE]`) plays a scenario through the normal pipeline and providers into a fresh campaign in a temporary folder. It writes a report in Markdown and JSON. For each turn the report has the player line, the narration, Scene now, cost by role and the check results. It ends with totals: checks passed per run, the average cost per turn, and the total cost. One run never writes to the hosted app or its volume.
- **Button:** a GitHub Actions workflow "Play-test", started by hand only (`workflow_dispatch`). Its inputs are the scenario (or "all"), the number of runs, and the extractor model (`haiku` or `sonnet`). The other roles use `deploy/aigm.toml`. It uses the repo secret `ANTHROPIC_API_KEY`. The report goes into the job summary and is uploaded as an artifact. A hard cap on turns per workflow run stops a mistake from running up the cost.
- Play-tests are **not** part of `pytest` or CI. Tests keep using the fake provider and no network (AGENTS.md rule 6). The runner's own logic (loading scenarios, checks, reports) is tested with the fake provider.
- A failing check is a finding to look into, not a broken build. Models vary between runs, so results are read as rates ("2 of 5 runs failed").
- **QA:** an agent or the planning project reads the report and turns findings into issues. There's no AI judge for narration in this first version.

**Why:** Play-testing by hand found real bugs that fake-provider tests can't see (companions dropped, NPCs not added, labels used as names), but repeating the same walk by hand is slow, and the human wants to play only when it matters. Fixed scenarios with real models make results comparable across fixes and model choices (for example, Haiku vs Sonnet as extractor). It rules out play-tests running on every push (cost, flaky results) and agents calling the live app.
**Status:** accepted

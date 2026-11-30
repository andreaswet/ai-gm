# D-014 · Commercial rulesets live in separate private repos, installed as plug-ins

**Date:** 2026-11-30

**Decision:**
- A commercial ruleset and its setting notes live in their own **private repository**, not in `ai-gm`. The first is `andreaswet/ai-gm-dragonbane` (Free League's Dragonbane).
- Each one is an installable Python package that exposes a `Ruleset`. The engine discovers installed rulesets through a Python entry-point group (`aigm.rulesets`) as well as the built-in `aigm.rulesets/` package. Core code still never imports a specific ruleset (golden rule 2). It goes through `aigm.registry`.
- The deployed image installs private rulesets at build time from their repos, using a read-only access token that is passed as a build secret. The token must not end up in an image layer, in the repo, or in logs. Building and testing `ai-gm` (CI, the Docker smoke test) must work without the token and without any private ruleset.
- Private repos follow the same rules as `ai-gm`: mechanics in code written in the agents' own words, and **no rulebook or setting text copied from the books**. Setting notes are the human's or the agents' own summaries. The human checks the mechanics against their own copy of the book.
- The same agents, workflow, labels and review rules apply in private repos. An issue that needs work in both repos says so and links both PRs.

**Why:** Dragonbane's third-party license covers tabletop supplements only. It has no SRD and does not license Free League's text, so its mechanics and setting can't go in the shared engine repo (golden rule 5). A separate repo keeps `ai-gm` clean and shareable, lets more games be added the same way, and means the engine can be made public without first pulling content out. It rules out keeping commercial ruleset code in `ai-gm`, even while `ai-gm` is private. The cost is a one-time build-token setup and agent access to a second repo.

This makes concrete the "private forks" in golden rule 5. The local `rulesets_private/` folder stays available for experiments, but it is never deployed.

**Status:** accepted

# AGENTS.md — shared rules for every coding agent

This file is the single source of truth for how agents work in this repo.
Codex reads it directly; Claude Code reads it through `CLAUDE.md`.

## What we are building
An AI game master that runs long, coherent tabletop-style campaigns.
The engine is **rules-agnostic**: game systems plug in as *rulesets*.
Read `docs/design/00-vision.md` and `docs/design/01-architecture.md` before your first task.

## Golden rules
1. **Rules live in code, never in prompts.** Dice, tests, damage and stats are resolved by a ruleset in Python. The LLM narrates outcomes; it never decides them.
2. **The core never imports a ruleset or a setting.** `src/aigm/core`, `memory`, `llm` and `pipeline` know only the `Ruleset` protocol in `src/aigm/ruleset.py` and general formats for setting content. Anything system-specific goes in `src/aigm/rulesets/<id>/`; setting names and content go in packs, never in code.
3. **All randomness is seeded and logged** through `aigm.dice.Dice`. A turn must be replayable from its seed.
4. **The narrator cannot change state.** State changes come from ruleset resolutions or validated state deltas only.
5. **No published material in the repo.** Rules, maps, place lists and lore from published games stay off GitHub, in packs under `AIGM_DATA_DIR`. Implement mechanics in code with your own wording.
6. **LLM calls go through `aigm.llm` providers.** Never call a vendor SDK directly from game code. Tests use the fake provider — no network in tests.
7. **Game state is kept in code.** Where the player is, who is present, names, stats and items are tracked and changed by code. A model may *propose* a change, and code checks and applies it. When a model keeps getting something wrong, fix it with a code rule or a required field, not another sentence in a prompt.
8. **Keep the code small.** Solve today's problem, not imagined future ones. Prefer changing or deleting code to adding new layers. No new dependency, setting or module unless the issue needs it, and say why in the PR. If a PR adds more than about 500 lines of non-test code, explain why it can't be smaller.

## How we collaborate (see `docs/workflow.md` for detail)
- Work only on issues labelled for you: `agent:claude` or `agent:codex`. Unlabelled or `agent:any` — comment to claim it first.
- Stay inside your issue's scope. If you must touch another lane's files, say why in the PR.
- Branch name: `<agent>/<issue-number>-<slug>`, e.g. `codex/4-llm-providers`.
- One issue → one PR. PR body uses the template and links `Closes #N`. Exception: Claude's Ravenseat queue sends one PR per batch, listing `Closes #N` for each issue (D-051).
- The *other* agent reviews every PR. The human merges. Codex reviews automatically on every push; see `docs/workflow.md`.
- Don't start play-test runs; the human runs them.
- Record any design decision a future agent could undo by accident as a new file in `docs/decisions/` (see its README for numbering).
- Questions for the human: open an issue labelled `needs:human` and stop work on that point.

## Acting on review findings
The human is not a programmer. Don't ask them to approve technical fixes.
- **Fix without asking:** bugs, failing tests and broken golden rules found in review — any severity, P2 included — as long as the fix stays inside the PR's own issue scope. Push the fix to the same PR and reply on the review thread with what you changed.
- **Ask first (`needs:human`):** changes to design or interfaces, work outside the issue's scope, or anything that contradicts `docs/design/` or `docs/decisions/`.
- **Disagree in the thread:** if you think a finding is wrong, reply explaining why instead of ignoring it. If the reviewer still disagrees after one round, label the PR `needs:human` and stop.
- Style-only suggestions: apply them if cheap, otherwise reply and move on.

## Code conventions
- Python 3.12+, type hints everywhere, `dataclasses` for data, `typing.Protocol` for interfaces.
- Format and lint: `ruff format` and `ruff check`. Tests: `pytest`. All must pass before you open a PR.
- Every ruleset must pass `tests/test_ruleset_contract.py`.
- Keep modules small. Prefer pure functions; side effects at the edges (DB, network).
- Prompts live in `prompts/` as versioned text files, not inline strings.

## Commands
```bash
pip install -e ".[dev]"
ruff format . && ruff check .
pytest
```

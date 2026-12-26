# AGENTS.md — shared rules for every coding agent

This file is the single source of truth for how agents work in this repo.
Codex reads it directly; Claude Code reads it through `CLAUDE.md`.

## What we are building
An AI game master that runs long, coherent tabletop-style campaigns.
One shared engine carries **standalone games**, each with its own rules, world, look and voice (D-383).
All new work is for the pirate game (`d20_dr`). Dragonbane (`d20`) sleeps: it keeps working and gets bug fixes only.
Read `docs/design/00-vision.md` and `docs/design/01-architecture.md` before your first task.

## Golden rules
1. **Rules live in code, never in prompts.** Dice, tests, damage and stats are resolved by a ruleset in Python. The LLM narrates outcomes; it never decides them. What captains do offstage is world-building, which is the GM's: the LLM decides it, and code checks it and keeps the facts (D-372).
2. **A game may use the engine; the engine never imports or names a game.** The engine is everything in `src/aigm` outside `rulesets/`. A game's home is `src/aigm/rulesets/<id>/`. There it may build whatever makes it better, its own world systems and prompts included, without a general version, and it never imports another game (D-383). Pirate-only code that is still in the engine moves out step by step; add no more of it.
3. **All randomness is seeded and logged** through `aigm.dice.Dice`. A turn must be replayable from its seed.
4. **The narrator cannot change state.** State changes come from ruleset resolutions or validated state deltas only.
5. **No published material in the repo.** Names and content we invent ourselves may live in a game's own code (D-383). Rules, maps, place lists and lore from published games stay off GitHub, in packs under `AIGM_DATA_DIR`. Implement mechanics in code with your own wording. Exception (D-069): text from the Voyage add-on and the Voyage world file's prompts may be copied, with a credit line; published game content inside those files still stays in packs.
6. **LLM calls go through `aigm.llm` providers.** Never call a vendor SDK directly from game code. Tests use the fake provider — no network in tests.
7. **Game state is kept in code.** Where the player is, who is present, names, stats and items are tracked and changed by code. A model may *propose* a change, and code checks and applies it. When a model keeps getting something wrong, fix it with a code rule or a required field, not another sentence in a prompt.
8. **Keep the code small.** Solve today's problem, not imagined future ones. Prefer changing or deleting code to adding new layers. No new dependency, setting or module unless the issue needs it, and say why in the PR. If a PR adds more than about 500 lines of non-test code, explain why it can't be smaller. Build a thing in the game first. Move it to the engine only when a second game being worked on needs the same thing and the move makes both simpler (D-383).
9. **The game comes before the engine.** When the best choice for the game and the general choice differ, take the game's (D-383).

## How we collaborate (see `docs/workflow.md` for detail)
- **Claude Code writes all code; Codex only reviews (D-061).** New issues get `agent:claude`. Open `agent:codex` issues and fixes on open Codex PRs move to Claude.
- Stay inside your issue's scope.
- Branch name: `<agent>/<issue-number>-<slug>`, e.g. `codex/4-llm-providers`.
- One issue → one PR. PR body uses the template and links `Closes #N`. Exception: Claude's Ravenseat queue sends one PR per batch, listing `Closes #N` for each issue (D-051).
- Codex reviews every PR automatically on every push. Claude merges a PR itself, with **Squash and merge**, once every line of the merge checklist in `docs/workflow.md` is true (D-061). Ravenseat batch PRs still use a merge commit (D-051).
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

## Screens the player sees (D-132)
- Every change to what the player sees follows `docs/ui-guide.md`.
- This is not a browser project anymore (D-393). Build and judge everything in 3D for Godot's desktop renderer, Forward+. The web version keeps working until the move is planned, but sets no limits.
- Design for desktop first. A phone sets no limits, but don't remove what works there (D-234).
- Claude runs the `ui-ux` agent (`.claude/agents/ui-ux.md`) in plan mode before building a new or changed screen, and in check mode before opening a PR that changes `src/aigm/web/` or text a ruleset shows the player. The PR's "How I tested it" gives the verdict. No PR opens while it says FIX FIRST.
- Codex reviews screen changes against the same guide.

## 3D assets (D-324, D-386, D-391)
- Look at real photographs or 3D scans before you design any 3D asset, plants, animals, people, clothes, hair and creatures included, and compare the result with them. Name them in the asset's notes. An AI-made picture is never the only reference, except for characters and monsters (D-391). The library, its study sheets and the list of concept art requests are in `reference-library/` in the project files.
- Look for textures at Poly Haven (CC0) first, and work them into the setting's own look (D-386).
- Record the source and licence of each picture or scan when you add it. Never copy a real private person's face. Never wait for a concept picture.
- Never call your own 3D asset finished. An independent reviewer decides that (D-326). Small props get at most three review rounds, then the builder finishes the last list alone (D-387).
- The pirate game must run well on an affordable PC (D-384), but its graphics never get worse for that. Any change for speed or memory that could be seen needs pictures before and after, and Andreas's yes, before it is merged (D-385).

## Commands
```bash
pip install -e ".[dev]"
ruff format . && ruff check .
pytest
```

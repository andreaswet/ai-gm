# Handoff for the next threads (2026-12-09)

Notes a fresh thread needs that are not obvious from the code or `docs/decisions/`.

## Andreas's goal
Build **all** the rulebook's rules, then run **one** paid play-test (about $4) before calling this the first "finished" version. Andreas approved that run. It should:
- compare the newest narrator with v8, and make the newest the default if it wins;
- measure the real cost per turn against the estimate of 2.4 to 2.6 cents (about 2.0 cents today with prompt caching);
- check that the rules and memory hold up.

Don't run it until every group below is merged.

## Remaining work, in order (one thread per group)
1. **Memory fixes:** #305 deaths, #306 crimes, #307 dated events, #308 place changes, #309 items left or lent, #310 lies, #311 what places say about you, #314 people get a new goal when theirs comes true or fails (old ones kept, like groups' past_goals from #303). Do #311 after #306, since it uses the crime records. A start on #305 is on branch `claude/305-deaths`. It has no tests or extractor prompt text yet, and the pipeline snapshot needs regenerating.
2. **Character creation and gear:** rulebook group 6 (ch2 and ch6). No issue yet.
3. **Combat and ranged attacks:** group 7, plus the open combat issues #177 and #167.
4. **Abilities:** group 8 (heroic and innate abilities). Needs a decision file first.
5. **Hazards and experience:** groups 10 (poison, disease, falling, water, hunger, cold, sleep; fear is done) and 11.
6. **Journeys, camp and food:** group 12.
7. **Magic:** group 9 (ch5, 101 rules). Needs a decision file first. **Andreas chose to include the optional magical mishap table** (rulebook p. 59) on 2026-12-09.

`reviews/book-grouped-plan.md` in the project files has the full group list and the rule counts (211 of 637 built before these threads).

## Things that are easy to miss
- **Prompt versions.** The extractor is at v18 and the narrator default is still v8, with v12 as the candidate. When a PR changes a prompt, bump its version once per release. Change an unreleased version in place rather than adding another.
- **Snapshots.** After a prompt or extractor-schema change, regenerate `tests/snapshots/<name>.v<N>.md` from `tests/test_prompt_templates.SNAPSHOT_CASES`. Regenerate `tests/snapshots/turn.json` with `tests/test_pipeline_snapshot.record()`, written with `json.dumps(..., indent=1, sort_keys=True)` and a trailing newline.
- **Prompt caching (PR 299).** Each role's system prompt is cached for an hour. Narrator v12's sheets block, above `=== cache ===`, is cached for 5 minutes. Keep per-turn text out of system prompts and below the cache mark, or the cache stops hitting.
- **Codex** reviews every push. Wait for its summary comment on the head commit before merging, and resolve its threads with `gh api -X POST repos/andreaswet/ai-gm/pulls/N/ccr/comments/<id>/resolve`.

# How to run a play-test

Open the repository's **Actions** tab, select **Play-test**, and click **Run workflow**.
Enter a file name from `playtests/` (such as `smoke.toml`) or `all`. Choose how many
times to run each scenario, and select `haiku` or `sonnet` to override the extractor.
Leave the extractor on `default` to use the model and rates in `deploy/aigm.toml`.
The workflow uses the repository's `ANTHROPIC_API_KEY` secret and caps the run at 150
turns across all scenarios and repeats.

Open the completed workflow run to see the Markdown report in the job summary. The
**playtest-report** artifact contains the full `report.md` and `report.json`. Read
failed checks as findings to investigate. The workflow can succeed with failed checks.

## Run locally

```sh
aigm playtest playtests/smoke.toml --config deploy/aigm.toml --runs 2 --out playtest-report
```

For live models, install the provider extras for your config and set the matching API
keys. You can pass a scenario directory to run all its top-level TOML files. The default
output directory is `playtest-report`. Use `--max-turns` to change the local 150-turn cap.
Each repeat starts a fresh temporary campaign with the scenario seed.

For an offline run, point `--config` at a TOML file with these settings.

```toml
[playtest]
fake = true
```

The scripted fake provider exercises the runner and reports without API keys. Prose
leaves the scene at its starting state, so some smoke checks will fail.

## Write a scenario

Set `name`, `ruleset` (its registered ID), `player` (the character name) and an integer
`seed`. Add one or more `[[turns]]` tables with a `say` line and any checks. The runner
checks the committed scene and rolls after each turn. Set `rolled` to a TOML boolean
(`true` or `false`). Use a string or a list of strings for the other checks. Text
matching ignores case. The first four checks look for substrings in an
entity's ID, name or label.

| Check | What passes |
| --- | --- |
| `location` | The current location matches each phrase. |
| `present` | Each phrase matches someone in the scene. |
| `absent` | Each phrase matches nobody in the scene. |
| `exists` | Each phrase matches a known entity anywhere in the campaign. |
| `named` | Each phrase matches whole words in a known entity's ID or label. That entity has a `name` without the same whole phrase. For example, `smith` can match `the village smith` named `Brenna`. |
| `rolled` | `true` when the turn rolled at least one die, `false` when it rolled none. |

See [smoke.toml](../playtests/smoke.toml) for scene checks and
[rolls.toml](../playtests/rolls.toml) for roll checks.

## Narrator style checks

The runner checks every turn automatically. The Markdown and JSON reports show
style results alongside separate state checks, with totals by run and scenario
and across the report. The totals include the average and longest word counts.

| Check | What passes |
| --- | --- |
| Length | At least 80% of the turns in a run (4 out of 5) have 80–200 words, including dialogue. Each turn reports its word count, and turns over 350 words are flagged separately. |
| Point of view | The player's name appears only in dialogue, if at all. The check matches the full name and ignores case. |
| Ending | The last prose paragraph, if there is one, does not end with `?`. A dialogue question is allowed. |
| Repetition | No sentence of six or more words repeats one from an earlier turn in the same run. Comparison ignores case and punctuation and includes the words spoken in dialogue. |
| Speaker | A dialogue paragraph has the form `Speaker (manner): "Words."`, with an optional manner and straight or curly double quotes. The speaker starts with a capital letter and is at most four words. The speaker can match part of an NPC's name or label in the committed scene on whole-word boundaries, ignoring case and a leading `the`. The player cannot be the speaker, including as "You". Other paragraphs count as prose. |

[smithy-stay.toml](../playtests/smithy-stay.toml) asks the narrator to supply a smith's
name and the name of her smithy, then stays in that scene for four more turns to
check for repetition. To compare narrator versions, run **Play-test** with the
same inputs on `main` and on the branch with the new narrator version.

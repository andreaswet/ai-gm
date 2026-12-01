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
checks committed state after the turn. Use a string or a list of strings for each check
type. Each string matches a case-insensitive substring in an entity's ID, name or label.

| Check | What passes |
| --- | --- |
| `location` | The current location matches each phrase. |
| `present` | Each phrase matches someone in the scene. |
| `absent` | Each phrase matches nobody in the scene. |
| `exists` | Each phrase matches a known entity anywhere in the campaign. |

See [smoke.toml](../playtests/smoke.toml) for a three-turn example.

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
If a model call stops a run, the job fails and both reports still show the error and
the turns that finished before it. The runner stops before starting any further runs.

## The 60-turn d20 evening

Run [evening-d20.toml](../playtests/evening-d20.toml) as the main long play-test: it is
the game actually played. It uses the d20 rules with the sample rules pack and the
Brackenreach setting, so it has a game clock (morning to night), coins and journeys. The
hero is a ferryhand made by the creator (the scenario's `hero` table picks creator steps
and rolls the rest), carrying a silver key and a few coins (`items` and `coins`).

Read it for: the ferry crossings running as journeys that take time, dusk arriving once
and staying past, payments coming out of the purse, a typed flight from the cutpurse on
turn 24 going through the leave-melee rule, and Brenna returning on turn 40 with the key
and the apples remembered. In the **Play-test** workflow, choose `evening-d20.toml` and
**1** run.

## Rumours and leads at sea

Run [sea-rumours.toml](../playtests/sea-rumours.toml) after changes to the map, quest
places or made-up quests (D-217, D-225). It uses the made-up Saltreach islands and the
d20_dr sample rules. Gullhaven has no written rumours, so its people, rumours and jobs are
made up in play. Read it for: a quest place on the map from the turn it is told, a vague
rumour that shows an area until it sharpens, distances that match code and stay the same
when asked twice, and the voyage to Thorn Landing. The report ends each run with a table
of the quest places made and a **Variety** summary: their types and areas, the quest kinds
code leaned towards (**Sparks** on each turn), and how often a kind came twice running.
In the **Play-test** workflow, choose `sea-rumours.toml` and **1** run; use **3** runs to
compare variety across seeds.

## The 60-turn evening (Simple d6)

Run [evening.toml](../playtests/evening.toml) as a cheaper check of the story side alone,
after every five merged PRs that change game code (D-033). Simple d6 has no clock and no
coins, so dusk and payments are only tested by the d20 evening. In the **Play-test** workflow, choose
`evening.toml` and **1** run. The scenario uses Simple d6 and the Brackenreach
sample setting. It checks travel, a fight and recovery, and whether the smith
who returns by description on turn 40 is the same saved character met on turn 4.
Read the return narration to see whether she remembers the silver key the player
handed her on turn 6. The identity check reads saved state.

Look for errors or an early stop, then check the cost on turn 60 against the
target of about $0.03 (D-267). Compare the average for turns 1–10 with the
average for turns 51–60 to see how cost changes as the campaign grows. Both reports
show each model role's percentage of the run's total cost and the final number
of saved entities, including the player and setting places. A cost window is
available when all ten of its turns finished. Role shares are zero when the run
spent nothing.

## Run locally

```sh
aigm playtest playtests/smoke.toml --config deploy/aigm.toml --runs 2 --out playtest-report
```

For live models, install the provider extras for your config and set the matching API
keys. You can pass a scenario directory to run all its top-level TOML files. The default
output directory is `playtest-report`. Use `--max-turns` to change the local 150-turn cap.
Each repeat starts a fresh temporary campaign. The seed shown in the report is the
scenario seed plus the repeat number minus one.

For an offline run, point `--config` at a TOML file with these settings.

```toml
[playtest]
fake = true
```

The scripted fake provider exercises the runner and reports without API keys. Prose
leaves the scene at its starting state, so some smoke checks will fail.

## The browser check

Every pull request also runs `tests/test_browser.py` in a real Chromium, at a desktop
(1440×900) and a phone (390×844) size, with the fake models and a fixed campaign seed. It
makes a hero, fights the made-up setting's cutpurse, undoes a turn, opens the dice, sheet,
People and Map, and takes a journey. A server error, a missing file or a script error in
the page fails it. The screenshots are kept as the `browser-screenshots` artifact of the CI
run. To run it locally:

```sh
pip install -e ".[dev,browser]"
playwright install chromium
AIGM_SCREENSHOTS=shots pytest tests/test_browser.py
```

A plain `pytest` skips it when Playwright or Chromium is missing.

`tests/test_fight3d_browser.py` does the same for the 3D fight page (D-259). It plays whole
fights by clicks with a stand-in for the Godot view, on a phone's size too, and tries the view itself where it has
been built (`python fight3d/build.py`, as CI does).

## Write a scenario

Bring the people you speak to into the scene first. Introduce them in the same
turn or an earlier turn, or use someone the setting pack already places there.
Show who is there when you return to a place and want to speak to someone again.

Set `name`, `ruleset` (its registered ID), `player` (the character name) and an integer
`seed`. Add one or more `[[turns]]` tables with a `say` line and any checks. The runner
checks the committed scene and rolls after each turn. Set `rolled` to a TOML boolean
(`true` or `false`). A string adds one text check and a list adds a separate check
for each entry. To accept alternatives as one check, use an inline table such as
`present = { any = ["barkeep", "innkeeper", "bartender"] }`. A list can include
strings and alternative groups. For `outside`, `absent` and `missing`, none of the
alternatives may match. The `inside` check takes one child and parent pair. Either side
can be a phrase or an alternative group. Text matching ignores case.
Entity searches look for substrings in the ID, name or label, with whole words for
`location`, `within`, `outside`, `named` and `missing`.

| Check | What passes |
| --- | --- |
| `location` | The current place itself matches the whole phrase; a place inside the expected one fails. Underscores within an ID keep it a single word. |
| `within` | The current place or one of its ancestors matches the whole phrase. Add `outside` to name a part where the party shouldn't be: `within = "alderbank"` with `outside = "east landing"` fails on the village's dock. |
| `outside` | Neither the current place nor any of its ancestors matches the whole phrase, using the same matching rules as `location`. For example, `outside = { any = ["tavern", "inn"] }` fails in an inn or its cellar. |
| `present` | Each phrase matches someone in the scene. |
| `absent` | Each phrase matches nobody in the scene. |
| `exists` | Each phrase matches a known entity anywhere in the campaign. |
| `missing` | No known entity anywhere in the campaign matches the whole phrase. A `barkeep` does not match `bar`. |
| `inside` | The child is inside the parent directly or through other places. For example, `inside = ["cellar", { any = ["tavern", "inn"] }]`. |
| `named` | Each phrase matches whole words in a known entity's ID or label. That entity has a `name` without the same whole phrase. For example, `smith` can match `the village smith` named `Brenna`. |
| `returning` | `{ turn = 5, match = "Brenna" }` finds one matching character (places don't count, so a place named "Brenna's Forge" is not a second Brenna) present on turn 5 and requires that same saved ID to be present now. Any other known entity matching the phrase fails the check. Use `match = { any = [...] }` to match both a name and a distinctive description. |
| `mentions` | Each phrase must appear as whole words in this turn's narration. A memory check: the phrase must not be in the turn's own `say`, so it tests what the narrator recalls, not an echo. |
| `rolled` | `true` when the player's action rolled at least one die, `false` when it rolled none. Foes' attacks don't count. |
| `hurt` | `true` when the player's HP is below their maximum, `false` when it is full. |
| `down` | Each phrase matches a known entity with 0 HP. |
| `sites` | At least this many places have been put on the map in play (D-217). |
| `vague` | Exactly this many leads still show only an area, not the spot. |
| `way` | `true` when every place the narration names that code has a way to is given code's length for it, in water or land. A narration that names no such place fails. |

See [smoke.toml](../playtests/smoke.toml) for scene checks,
[rolls.toml](../playtests/rolls.toml) for roll checks and
[combat.toml](../playtests/combat.toml) and [combat-bear.toml](../playtests/combat-bear.toml) for fights (D-033).
A scenario never makes a foe appear by the player's words (D-077): it names a
`setting` and one of its `start`s, which sets up the place and the people present
before turn 1, as a GM's prep would. [claimed-threat.toml](../playtests/claimed-threat.toml)
checks that a threat the player makes up does not become real. [places.toml](../playtests/places.toml)
checks nested places and that ordinary scenery stays out of the entity list.
The Scene now report shows the current place followed by its saved ancestors.

Both reports count the narrative facts saved per turn and sum them by run, scenario
and report. A newly saved entity counts once, plus once for each attribute proposed
by the extractor and accepted. A new attribute on an existing entity counts once.
Scale and containment filled in by the engine do not count.

For each turn with a roll, both reports show the resolved action, attribute, odds
word, dice and result, including every attack by a foe. Scene now lists the HP of the
player and of everyone present who has HP. The totals count test actions that used each odds word, including
`normal` when default odds apply.

## Narrator style checks

The runner checks every turn automatically. The Markdown and JSON reports show
style results alongside separate state checks, with totals by run and scenario
and across the report. The totals include the average and longest word counts.

| Check | What passes |
| --- | --- |
| Length | At least 80% of the turns in a run (4 out of 5) have 80–200 words, including dialogue. Each turn reports its word count, and turns over 350 words are flagged separately. |
| Point of view | The player's capitalised name appears only inside quotation marks, if at all. The check matches the full name on word boundaries. |
| Ending | The last prose paragraph, if there is one, does not end with `?`. A dialogue question is allowed, and so is the question code asked for (D-201). |
| Repetition | No sentence of six or more words repeats one from an earlier turn in the same run. Comparison ignores case and punctuation and includes the words spoken in dialogue. |
| Speaker | A dialogue paragraph has the form `Speaker (manner): "Words."`, with an optional manner and straight or curly double quotes. The speaker starts with a capital letter and is at most four words. The speaker can match part of an NPC's name or label in the committed scene on whole-word boundaries, ignoring case and a leading `the`. The player cannot be the speaker, including as "You". Other paragraphs count as prose. |

[smithy-stay.toml](../playtests/smithy-stay.toml) asks the narrator to supply a smith's
name and the name of her smithy, then stays in that scene for four more turns to
check for repetition. Each run also lists phrases of four or more words that recur
in at least three distinct turns, ignoring case and punctuation. The report keeps
a shorter phrase contained in a longer one only if the shorter phrase appears in
more turns. This list includes dialogue and speaker manner tags and does not affect
check results. To compare narrator versions, run **Play-test** with the
same inputs on `main` and on the branch with the new narrator version.

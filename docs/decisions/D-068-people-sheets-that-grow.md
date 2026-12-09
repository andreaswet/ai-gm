# D-068 · People get a full sheet that grows, rooted in the setting

**Date:** 2026-12-09

**Amends:** D-032 ("Infer, don't invent", what `description` and `notes` hold, and their word limits). Where they differ, D-068 wins. D-032's other rules stay: code keeps places, names and stats; a rewrite over its limit is rejected; hidden fields never reach the player's browser.

**Decision:**

**Invented, then fixed.** When a character is first named, the AI writes their sheet, including a past and at most one secret. From then on these are facts: later rewrites may add to them but must not contradict them. Shared world events (who rules, what happened in town) are never invented this way; they come from the setting and from play.

**Rooted in the setting.** Every sheet is built from the setting, not from generic fantasy:
- Before writing, the AI gets the setting material for where the character lives: the matching lore pack entries (D-014), the place's description (D-030), and short lines for people and groups already saved there.
- Required field `roots`: one to three ties to the setting, each naming a saved place, lore entry or character by ID (their home, a group they belong to, a custom they keep, an event that touched them). Code rejects an ID that doesn't exist.
- The ruleset may supply who people are in its game: kin and profession lists, and stock stat types, through a ruleset hook (Dragonbane: kin and profession from the rules pack). The setting pack may supply its own personality types, names and customs. The core knows neither (golden rule 2); the generic fallback is a short type list in our own words.

**Step 1, when a character gets a name.** Code first picks a personality type at random with the turn's seeded dice (golden rule 3), plus kin and profession from the ruleset hook when it has one. The AI then fills required fields; code rejects a sheet with a field missing or over its limit (golden rule 7).
- Seen by the player (together they form `description`):
  - `looks`: one or two sentences, outside only.
  - `public_life`: what they do, where they are usually found, how people know them.
  - `voice`: how they talk.
  - `fighting`: how they fight, or why they don't.
  - `temperament`: one word or phrase (stubborn, ambitious, hot-tempered).
- Hidden:
  - `past`: two to four sentences: the event that shaped them and what they took from it.
  - `core`: who they are on an ordinary day.
  - `wants`: the long-term wish that drives their choices.
  - `moment_of_truth`: what they do when things get really bad.
  - `secret`: optional, one sentence.
  - `romance`: optional, one of a short fixed list of attitudes in our own words (shy and flustered, guarded after an old hurt, already devoted to someone, not interested, and so on).
  - `roots`: see above.
- Every sheet must also show something endearing, a sense of humor and something surprising, worked into the fields where they fit.

**Step 2, when they start to matter.** Code triggers it when the player meets them again in a later scene, their relationship moves a step (D-067), or they join as a companion. The AI adds:
- `trusted`: how they act once they trust you.
- `teaches`: a skill they would teach, and their price.
- `likes` and `dislikes`: short lines (a companion's approve and disapprove lines from D-067 are these).
- `link`: one tie to another existing character, by ID.

**Unnamed people stay thin.** "The barkeep" gets no sheet until named, to keep the cost per turn down.

**Numbers in code.** Type lists, field limits (replacing D-032's 100 and 200 words) and the step 2 triggers are constants, tuned after play-tests without a new decision.

**Why:** Andreas wants people who feel real from the first meeting and stay consistent over a long campaign, so stories can grow out of them. A full sheet written once and saved gives depth and consistency; seeded random types give variety; required ties to saved places, lore and people keep everyone rooted in the setting; and spending more words only on people who return keeps cost down.

**Status:** accepted

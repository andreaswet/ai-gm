# D-068 · People get a sheet that grows: invented at first naming, deepened when they matter

**Date:** 2026-12-09

**Amends:** D-032 ("Infer, don't invent", and what the hidden `notes` hold). Where they differ, D-068 wins. D-032's other rules stay: code keeps places, names and stats; rewrites over the word limit are rejected; hidden notes never reach the player's browser.

**Decision:**
- **The AI may invent a person's inner life.** When a character is first named, the AI writes a short past for them and may give them one secret. These become facts: later rewrites may add to them but must not contradict them. Events in the shared world (who rules, what happened in town) are still never invented this way.
- **Step 1, when a character gets a name.** Before the AI writes, code picks a personality type at random with the turn's seeded dice (golden rule 3) from a short list of types in our own words. The AI fills required fields (golden rule 7; code rejects a sheet with a field missing or over its limit):
  - `voice`: how they talk, one line.
  - `core`: who they are on an ordinary day.
  - `wants`: the long-term wish that drives their choices.
  - `moment_of_truth`: what they do when things get really bad.
  - `past`: one or two sentences: the event that shaped them and what they took from it.
  - `secret`: optional, one sentence.
- **Step 2, when they start to matter.** Code triggers it when the player meets them again in a later scene, their relationship moves a step (D-067), or they join as a companion. The AI adds:
  - `trusted`: how they act once they trust you.
  - `teaches`: a skill they would teach, and their price.
  - `likes` and `dislikes`: short lines (a companion's approve/disapprove lines from D-067 are these).
  - `link`: one tie to another existing character, by ID.
- **Unnamed people stay thin.** "The barkeep" gets no sheet until named. This keeps cost per turn down.
- **Where it lives.** The fields are hidden like `notes` and replace its free text for wants and traits. The player still reads only `description`.
- **Numbers in code.** The type list, field word limits, and the step 2 triggers are constants, tuned after play-tests without a new decision.

**Why:** Andreas wants people who feel alive from the first meeting, not only after many turns. Inventing a fixed past at creation, and saving it, keeps it consistent. A random type from seeded dice gives variety the model alone doesn't. Spending more words only on people who come back keeps the cost low.

**Status:** accepted

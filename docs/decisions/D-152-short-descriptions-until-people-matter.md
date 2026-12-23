# D-152 · Short descriptions until a person matters

**Date:** 2026-12-16

**Amends:** D-032 (what `description` holds) and D-068 (step 1 forms the description). Where they
differ, D-152 wins.

**Decision:** A person's `description`, the text the player reads in the People tab, grows with how
much the person matters.
- **Minor people** (no sheet, or a sheet still at step 1): one or two short sentences of look and
  role, at most 30 words, such as "The barkeep of the Green Kraken, gruff and large enough to stop a
  fight." Their name is in `name`, and what they said or did stays in the turn's history, not here.
  Code keeps the whole sentences that fit in 30 words and drops the rest, for new people and
  rewrites alike (golden rule 7). The People tab shows the same cut for people saved before this
  change.
- **Step 1 of the sheet** no longer writes the description. It writes one from the sheet's `looks`
  only when the person has none. The public sheet fields (looks, public life, voice, fighting,
  temperament) go to the narrator with the rest of the sheet, so nothing is lost.
- **People who matter** (sheet at step 2: met again in a later scene, a relationship step moved, or
  they joined, D-068; or a companion, even one whose sheet was never written): step 2 keeps the short line, which may hold a lasting change, and adds the sheet's voice, fighting and temperament (all public fields when there is no line), and the
  extractor may rewrite it up to D-032's 100 words with what the player has seen or been told.
- The extractor sees the sheet's `step` (added to D-151's list) so it knows which limit applies.

**Why:** Andreas found a one-scene gossip at a dice table with a long text mixing her looks, what
she told the player, her name and her past. A card should say who someone is at a glance; only
people who keep turning up earn more. The cut is in code because a prompt sentence alone did not
hold. Shorter records also make every prompt that carries them cheaper. This rules out long
descriptions for people met once, and story events in any description of a minor person.

**Status:** accepted

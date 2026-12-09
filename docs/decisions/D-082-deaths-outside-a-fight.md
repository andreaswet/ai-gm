# D-082 · A death outside a fight is kept in the records

**Date:** 2026-12-09

**Decision:**
- The extractor reports `deaths` when the narration shows or confirms that a saved character died outside a fight (a hanging, poison, a trap, a body found): the character's `id` and a `cause` of at most 15 words. A rumour is not a death.
- Code accepts a row only for an existing, living, non-player character, then sets `dead: true`, takes them out of the scene, and fails the open jobs they gave with the cause as the reason. The usual upkeep follows: they leave factions and are no longer "usually here". The dead give no new jobs.
- Player characters still die only through the ruleset (golden rule 1).

**Why:** Before this, only fight damage set `dead`, so a person the story killed stayed alive in the records (issue 305). Code keeping the flag follows golden rule 7.

**Status:** accepted

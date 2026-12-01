# D-015 · Character and lore keeper

**Date:** 2026-12-01

**Decision:**
- **New model role, `keeper`**, configured in `aigm.toml` like the other roles. Which model each role uses is a config choice, not part of this decision. The pipeline becomes intent → resolve → narrate → extract → keep. This amends D-008.
- **Split of work.** The extractor keeps simple facts about the scene, locations and items. The keeper owns people and factions and, once D-014 lands, lore entries. Neither role creates a record the other owns.
- **Recognising returning characters.** Before the keeper runs, memory is searched using the narration as well as the player's input. The keeper gets the matching existing records, so a character who returns without being named is matched to their existing record instead of being created again.
- **Current-state rewrites.** For records it owns, the keeper may rewrite descriptive text so it describes how things are now. This is an exception to "never overwrite existing facts". It never touches stats or other mechanical attributes. Turn history stays in events, so nothing is lost.
- **Update criteria.** Only lasting changes established in play: death, injury that lasts, a change of loyalty, role or location, something destroyed. Not temporary moods, passing remarks, rumours or plans.
- **Limits.** Each rewritten description stays within `keeper_max_words` (default 150). Over-long proposals are rejected.
- **Same safety as today.** The keeper only proposes deltas. Code validates and applies them (D-003, D-005). Its output is stored with the turn, so replay gives the same result.

**Why:** Long campaigns are the point of the project. Keyword search on the player's input alone misses unnamed returning characters, which creates duplicates. The extractor also can't let records change over time. Recognising people and rewriting their records takes more judgement than simple fact extraction, so it gets its own role, which can be given its own model in config.
**Status:** proposed

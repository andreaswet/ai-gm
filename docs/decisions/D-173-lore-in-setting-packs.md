# D-173 · Lore lives in the setting pack, and a campaign keeps its own versions in its record

**Date:** 2026-12-16

**Decision:**
- **Lore is part of a setting pack** (D-030), in a `lore` folder: one TOML file per entry with `id`, `title`, `tags`, `summary` (at most 40 words) and `body` (at most 250 words). A bad entry stops the pack loading, like any other pack problem. Loading never writes to the pack.
- **Code picks the lore for each turn.** The narrator gets at most `lore_max_entries` entries (5), ranked by the words they share with the player's input, the last narration, the scene summary and the names of the places around and the people present. A word in the title or tags counts three times one in the summary or body. An entry that matches nothing is left out; ties keep the pack's order. No model call and no dice, so replay gives the same lore.
- **A campaign's changed version of an entry is kept in the campaign record** (`@campaign`, key `lore`, by entry ID), set only by code with a state delta. It replaces the pack's summary and body for that campaign only. Title, tags and ID never change. Older campaigns need no migration.
- **The extractor proposes lore changes (#43).** On a turn whose brief gave lore, the extractor may fill `lore_changes`: an entry ID from that brief and its whole new summary and body. Its prompt (`lore_change.v1.md`) asks only for lasting changes (D-015's criteria: burned, destroyed, killed, overthrown, taken), never fights, rumours, threats, plans or moods. Code drops a row that names an entry not given this turn, breaks a word limit or changes one entry twice, and applies the rest in one delta after the turn's other campaign-record changes. There is no separate keeper role; the extractor already keeps people (#41).
- This amends D-014: "the campaign database stores an updated version" now means the campaign record inside game state, not a table of its own.

**Why:** A setting already is one folder, so lore belongs beside its places. Keeping changed versions in game state makes them follow undo and replay for free, and lets the lore keeper (#43) propose them as ordinary deltas. Word matching in code is cheap and predictable for packs of a few hundred entries; a search index can come later if packs grow. Rules out: lore picked by a model, lore entries as game entities (they would show up as people and places), and changing pack files.

**Status:** accepted

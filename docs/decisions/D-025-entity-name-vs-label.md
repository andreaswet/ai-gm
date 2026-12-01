# D-025 · An entity's proper name is kept apart from its label

**Date:** 2026-12-01

**Decision:** Characters and places have two text attributes for what they are called:
- `label` — a short description, such as "the smith" or "the tavern". The extractor must give every new character and place a `label`.
- `name` — a proper name, such as "Brannoc" or "The Cold Anvil", present only once the story gives one. The extractor never stores a description as `name`.

Rules that follow from this:
- `extractor.v4.md` is the new default (supersedes the "short `name`" rule that D-021 added in `extractor.v3`). When the narration gives a proper name to an existing entity without one, the extractor proposes it as a new attribute: `create` on path `name`, which D-008 already allows.
- `narrator.v3.md` is the new default. In retrieved memory each entity is shown as `id (kind) [name: …; label: …]`, with `name: none yet` when it has no proper name. When such a character is asked for their name, or such a place is named in the story, the narrator makes up a fitting proper name instead of treating the label as one. The extractor then records it on that turn.
- **Display** (What the narrator saw, Scene now, the summary): "Name (id)" when there is a name, else "label (id)", else the ID. `aigm.core.names` holds this rule so every view uses it.
- **Memory search** indexes `label` as well as `name` and `description` (schema migration 5, which also indexes labels already stored).
- **Renames:** changing a `name` that already exists needs a `set`, which the extractor may not propose (D-008). That is left to the character and lore keeper (#41/#43, D-015).
- **Existing campaigns:** entities with only a `name` keep showing and searching as before. No migration of entity data.
- Player characters are out of scope; their `name` comes from the ruleset.

**Why:** In play-testing the extractor stored `name: "Smith"` for an unnamed smith, and the narrator then answered "What is your name?" with "Folk here call me Smith." A description stored as a name locks the character to it, and a tavern stored as "Tavern" never picked up the name "The Cold Anvil" the barkeep gave it. Keeping the two apart lets the story name things when it gets there. It rules out using `name` for descriptions.
**Status:** proposed

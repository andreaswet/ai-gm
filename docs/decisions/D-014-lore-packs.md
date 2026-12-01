# D-014 · Lore packs: read-only setting lore with per-campaign updates

**Date:** 2026-12-01

**Decision:**
- **Lore pack.** A setting's pre-existing lore is a lore pack: a folder of entries, separate from rulesets, so a setting can be used with different rules and the reverse. Each entry has an `id`, a `title`, `tags`, a one-line `summary` and a prose `body`.
- **Read-only and shared.** The game never modifies a lore pack. All campaigns that use the pack read the same files.
- **Per-campaign updates.** When play changes the world, the campaign database stores an updated version of the lore entry. That version replaces the original for that campaign only. Campaign memory wins over the pack. The character and lore keeper (D-015) proposes these updates.
- **Retrieval.** The narrator sees the summary and body of the most relevant entries, up to `lore_max_entries` per turn (default 5), using the campaign's version where one exists.
- **Location.** Lore packs load from a folder under `AIGM_DATA_DIR` (the storage volume in production). The repo contains only the format and a small made-up example pack. Copyrighted setting material never goes in the repo (golden rule 5).

**Why:** Setting lore exists before play, is shared across campaigns and is too large to send every turn. Keeping the pack read-only protects other campaigns and replay. Per-campaign updates let the world change.
**Status:** proposed

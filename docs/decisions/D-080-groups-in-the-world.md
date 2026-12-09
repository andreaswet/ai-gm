# D-080 · Groups the story names are kept, with their standing toward the player

**Date:** 2026-12-09

**Amends:** D-059. Its "no built-in factions" point now applies only to the game shipping none. Its "no faction reputation" point is replaced. Player-founded factions stay as D-059 says.

**Decision:**
- **Saving a group.** The extractor may create a `faction` when the narration names an organised group (a guild, a cult, a noble house, the town watch) and shows at least one saved character belonging to it. Code checks three things: the name appears in the narration, there is no faction with the same name, and every member is an existing, living character. A group named only in the player's words founds the player's own faction (D-059), so the player's words alone never create a group in the world (D-077).
- **Members.** Any saved character the story shows belonging to the group may be added, not only those present. The dead leave, as for founded factions.
- **Standing.** Each group in the world keeps a `standing` with the player, written only by code. It starts at 0 (Neutral) and uses D-067's steps and act prices:
  - An act on the group itself, reported in `acts` with the faction's ID, counts in full.
  - An act on a member counts half (`MEMBER_SHARE`).
  - Betrayal and defining acts stay between two people.
  - Each group changes once a turn, within D-067's per-turn limit.
- **What the narrator sees.** When a member is present, the brief lists the group, its standing step and its description. A member acts on both their own relationship and their group's standing.
- **Story only.** No dice change, no money, no rivalries between groups. Crimes and wanted status are issue 306.

**Why:** Andreas wants groups remembered, so a guild the player robbed doesn't greet them warmly 30 turns later (issue 303). Pricing standing with D-067's rules keeps it in code (golden rule 7) and consistent with how people feel.

**Status:** accepted

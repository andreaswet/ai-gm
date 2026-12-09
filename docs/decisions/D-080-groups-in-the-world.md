# D-080 · Groups the story names are kept, with their standing toward the player

**Date:** 2026-12-09

**Amends:** D-059. Its "no built-in factions" point now applies only to the game shipping none. Its "no faction reputation" point is replaced. Player-founded factions stay as D-059 says.

**Decision:**
- **Saving a group.** The extractor may create a `faction` without `"founded": true` when the narration names an organised group (a guild, a cult, a noble house, the town watch) and shows at least one saved character belonging to it. Code checks three things: the name appears in the narration, there is no faction with the same name, and every member is an existing, living character. The player founds their own faction only with `"founded": true` and the name in their own words (D-059); mentioning a group is not founding it, and the player's words alone never create a group in the world (D-077).
- **A goal.** Each group in the world has one `goal`: what it wants now, one line of at most 20 words. Code refuses a new group without one. Members work toward it on their own, so the group drives the story instead of being filler. When the goal comes true or can no longer happen, the extractor sets a new one, and code moves the old one to the group's `past_goals` (code only) with the turn.
- **Members.** Any saved character the story shows belonging to the group may be added, not only those present. The dead leave, as for founded factions.
- **Standing.** Each group in the world keeps a `standing` with the player, written only by code. It starts at 0 (Neutral) and uses D-067's steps and act prices:
  - An act on the group itself, reported in `acts` with the faction's ID, counts in full.
  - An act on a member counts half (`MEMBER_SHARE`).
  - Betrayal and defining acts stay between two people.
  - Each group changes once a turn, within D-067's per-turn limit. A member killed this turn still counts toward their group.
- **What the narrator sees.** When a member is present, the brief lists the group, its standing step, its goal, the last goal it had, and its description. A member acts on their own relationship, works toward the group's goal and treats the player by its standing.
- **Story only.** No dice change, no money, no rivalries between groups. Crimes and wanted status are issue 306.

**Why:** Andreas wants groups remembered, so a guild the player robbed doesn't greet them warmly 30 turns later (issue 303). He also wants groups to matter to the story, not fill it, so each has a goal it pursues and a history of goals reached or given up. People's goals get the same rule in issue 314. Pricing standing with D-067's rules keeps it in code (golden rule 7) and consistent with how people feel.

**Status:** accepted

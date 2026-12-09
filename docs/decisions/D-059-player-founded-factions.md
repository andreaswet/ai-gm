# D-059 · Players may found their own factions

**Date:** 2026-12-09

**Amends:** D-032 (its "No factions" point). Everything else in D-032 stays.

**Decision:**
- **No built-in factions.** The game ships with none, and the extractor never creates a faction on its own. A group named in the story is still only mentioned in characters' texts (D-032).
- **The player may found one.** When the player's own input in a turn founds a group and names it ("I found the Lantern Company"), the extractor may add a `faction` entry. Code accepts a new faction only if its name appears in that turn's player input; otherwise it is rejected. The player is its founder.
- **What a faction keeps:**
  - `name`
  - `description`: what the group is for and what it has done, as play has shown it. The player can read it. Word limit is a code constant, starting at 100.
  - `members`: IDs of characters who joined. A character joins when the story shows them agreeing to. Code accepts a join only for an existing character present in the scene, and removes a member who dies or whom the story shows leaving.
- **Story only.** A faction has no stats, money or reputation, and never changes dice. The narrator gets it as context.
- **Old faction entries** saved before D-032 are left as they are.
- **Order of work.** A new issue, after #41. Showing the faction to the player joins the People tab issue (D-032 step 3).

**Why:** The human wants players to be able to start their own group, but not a world full of pre-made factions to track. Tying a new faction to the player's own words is a code rule (golden rule 7), so the extractor can't invent factions from the narration. Keeping members to present characters stops off-screen recruiting. This rules out built-in or pack factions, NPC-founded factions, faction reputation, and rivalries between factions for now.

**Status:** proposed

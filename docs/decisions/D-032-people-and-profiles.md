# D-032 · People: the extractor keeps them, the player sees profiles

**Date:** 2026-12-03

**Amends:** D-015, D-008, D-026 and D-029. Where they differ, D-032 wins.

**Decision:**
- **No keeper role.** The keeper from D-015 is not built. Its work goes to the extractor, which already reads every narration. The turn stays intent → resolve → narrate → extract (D-008). Lore entries go to the extractor too, later (#43).
- **No factions (amends D-029).** The game saves its own entries for only three kinds: `character`, `place` and `item`. Code rejects new faction entries. A faction named in the story can be mentioned in a character's texts. Faction entries already saved in old campaigns are left as they are.
- **Two texts for each character:**
  - `description`: what the player knows (looks, role, and what they have seen or been told). The player can read it. At most 100 words.
  - `notes`: hidden. What they want once play has shown it (D-026), their secrets, and a few short traits ("nosy: opens things he shouldn't"). Only the AI reads it. At most 200 words.
- **Only what play has shown.** The extractor records what the narration showed. It doesn't invent a past or hidden motives.
- **Rewrites show how things are now.** The extractor may rewrite either text when play shows a lasting change: death, a lasting injury, a change of loyalty, role or home, or the loss of something important to them. Moods, passing remarks, rumours and plans are not recorded. A rewrite over its word limit is rejected and the old text stays.
- **Relationship.** Each character has a relationship score with the player, from −100 to 100, starting at 0. When the player does something friendly or hostile toward a character, the extractor reports it as small (1–2 points) or large (3–5 points) and picks the number. Neutral acts are not reported and change nothing. Code rejects a number outside its range, allows at most one change per character per turn, and keeps the score between −100 and 100. The score falls into seven steps:
  - Hostile: −100 to −70
  - Unfriendly: −69 to −40
  - Wary: −39 to −20
  - Neutral: −19 to 19
  - Warm: 20 to 39
  - Friendly: 40 to 69
  - Close: 70 to 100

  The AI and the profile both use the step; the profile also shows the score on a bar. The score affects the story only, never the dice.
- **Where they are (golden rule 7).** Code keeps each character's last known place. Present characters are where the player is. Characters who are left behind stay where they were left. No model decides this.
- **What code allows.** Apart from adding new things (D-008), the extractor may only replace `description` and `notes` of an existing character and report friendly or hostile acts. Code rejects everything else, so stats, names and places can't change this way. Place descriptions still never change in play (D-030).
- **Returning people.** When the narration describes someone without naming them and they match an existing character, the extractor uses that character's record. It gets full records only for present characters, the current place chain, and records found by searching memory with the narration and the player's input. Every other entity is one short line (ID and name or label), so the extractor's cost doesn't grow with every character ever met.
- **People tab.** The play page gets a People tab in the book theme (D-028), listing every character the player has met: anyone who has been in the scene with them at least once. Each profile shows the name (or label, D-025), the last known place, the relationship step and bar, health when the ruleset keeps it (through a ruleset hook, D-028), and the description. Hidden notes are never sent to the player's browser.
- **History stays.** Each turn's event still shows what the texts said before. The extractor's output is stored with the turn, so replay gives the same result.
- **Milestone 1** gains point 10 (see `docs/milestones/01-playable-evening.md`).

**Why:** Turns already cost about 2 ¢, the milestone's limit. A separate keeper would add a model call; folding it in makes one existing call a little bigger, and trimming the extractor's input saves more than that. It also avoids an ordering problem: a new character must exist before the extractor reports them arriving. The human wants profiles like the ones in Voyage, so what the player sees and what stays hidden need separate texts. The AI judges how big a friendly or hostile act was, within ranges that code enforces. Where people are is kept by code because the narrator has moved characters while they were off-screen. Factions won't be needed for a long time. This rules out a separate keeper for now, faction entries, invented backstories, portraits, and one text shared by the player and the hidden notes.

**Later:** the extractor will be renamed the "state engine" in a change of its own.

**Status:** proposed

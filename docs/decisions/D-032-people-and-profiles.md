# D-032 · People: the extractor keeps them, the player sees profiles

**Date:** 2026-12-03

**Amends:** D-015, D-008, D-026 and D-029. Where they differ, D-032 wins.

**Decision:**
- **No keeper role.** The keeper from D-015 is not built. Its work goes to the extractor, which already reads every narration. The turn stays intent → resolve → narrate → extract (D-008). Lore entries go to the extractor too, later (#43).
- **No factions (amends D-029).** The game saves its own entries for only three kinds: `character`, `place` and `item`. Code rejects new faction entries. A faction named in the story can be mentioned in a character's texts. Faction entries already saved in old campaigns are left as they are.
- **Two texts for each character:**
  - `description`: what the player knows (looks, role, and what they have seen or been told). The player can read it.
  - `notes`: hidden. Only the AI reads it. What the character wants, a few short traits ("nosy: opens things he shouldn't"), and secrets the story has hinted at.
- **Infer, don't invent.** The extractor may infer wants and traits from what a character has said and done, as a game master would. It never invents events, a past, or secrets the story hasn't hinted at.
- **Rewrites show how things are now.** The extractor may rewrite either text when play shows a lasting change: death, a lasting injury, a change of loyalty, role or home, or the loss of something important to them, or when it has learned what they want. Moods, passing remarks, rumours and plans are not recorded. A rewrite over its word limit is rejected and the old text stays.
- **Where they are (golden rule 7).** Code keeps each character's last known place. Present characters are where the player is. Characters who are left behind stay where they were left. No model decides this.
- **What code allows.** Apart from adding new things (D-008), the extractor may only replace `description` and `notes` of an existing character and, once the relationship step below is built, report friendly or hostile acts. Code rejects everything else, so stats, names and places can't change this way. Place descriptions still never change in play (D-030).
- **Returning people.** When the narration describes someone without naming them and they match an existing character, the extractor uses that character's record. It gets full records only for present characters, the current place chain, and records found by searching memory with the narration and the player's input. Every other entity is one short line (ID and name or label), so the extractor's cost doesn't grow with every character ever met. Recognition comes first: if trimming makes the returning-NPC test fail, the extractor gets more, not less.
- **Relationship.** Each character has a relationship score with the player, from −100 to 100, starting at 0. When the player does something friendly or hostile toward a character, the extractor reports it as small or large and picks a number within that size's range. Neutral acts are not reported and change nothing. Code rejects a number outside its range, allows at most one change per character per turn, and keeps the score between −100 and 100. The score falls into seven steps: Hostile, Unfriendly, Wary, Neutral, Warm, Friendly, Close. The AI and the profile both use the step; the profile also shows the score on a bar. The score affects the story only, never the dice.
- **People tab.** The play page gets a People tab in the book theme (D-028), listing every character the player has met: anyone who has been in the scene with them at least once. Each profile shows the name (or label, D-025), the last known place, the relationship step and bar, health when the ruleset keeps it (through a ruleset hook, D-028), and the description. Hidden notes are never sent to the player's browser.
- **Starting numbers, tuned in code.** These are constants in code, changed after play-tests without a new decision:
  - word limits: `description` 100, `notes` 200
  - relationship points: small 1–2, large 3–5
  - steps: Hostile −100 to −70, Unfriendly −69 to −40, Wary −39 to −20, Neutral −19 to 19, Warm 20 to 39, Friendly 40 to 69, Close 70 to 100
- **Order of work.**
  1. #41: no keeper, no factions, the two texts, last known place, trimmed input. #41 measures each model's cost per turn before and after, and passes a returning-NPC test (Milestone 1, point 3).
  2. The Dragonbane rules (Milestone 1, point 4).
  3. Relationship and the People tab, in one later issue, once #41 shows recognition works and turns cost under 2 ¢.
- **History stays.** Each turn's event still shows what the texts said before. The extractor's output is stored with the turn, so replay gives the same result.
- **Milestone 1** gains point 10 (see `docs/milestones/01-playable-evening.md`). It is the last point added before the milestone is done.

**Why:** A separate keeper would add a model call every turn, and turns already cost about 2 ¢, the milestone's limit. Folding it into the extractor avoids that, and avoids an ordering problem: a new character must exist before the extractor reports them arriving. Trimming the extractor's input targets the cost we have measured. The human wants profiles like the ones in Voyage, so what the player sees and what stays hidden need separate texts. Voyage writes hidden notes in advance; ai-gm records after the story, so the notes hold what can be inferred from play, not invented backstory. The AI judges how big a friendly or hostile act was, within ranges that code enforces. Where people are is kept by code because the narrator has moved characters while they were off-screen. The numbers are first guesses, so they live in code where play-tests can tune them. Relationship and the People tab wait until recognition and cost are proven, because they add judgement jobs to the extractor and a new screen. Factions won't be needed for a long time. This rules out a separate keeper for now, faction entries, invented backstories, portraits, one text shared by the player and the hidden notes, and more Milestone 1 points.

**Later:** the extractor will be renamed the "state engine" in a change of its own.

**Status:** proposed

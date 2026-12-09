# D-070 · A state of mind for each person present, and who knows what

**Date:** 2026-12-09

**Amends:** D-032 (what is kept per character, what the narrator gets per person). Builds on D-067 and D-068.

**Decision:**

**State of mind, every turn.**
- The intent call, which already runs before narration, also writes one `mind` line for each named character present (not the PCs, not unnamed extras). No new model call.
- Fixed shape, adapted from Voyage (used with permission): `<feeling>, <stance> (<cause>); <someone or something else here>; <their own concern>`. At most 25 words, plain words, present tense, no dialogue, no plans.
- `stance` is one of five words, checked by code: friendly, calm, wary, on edge, afraid.
- Feelings carry over: the call gets last turn's mind lines and changes a feeling only when something in the story gives a reason. Fear needs a real threat.
- The narrator gets each mind line and plays the person from it. The line is stored with the turn, so replay gives the same story.
- A mind line is mood, not state. It never changes the relationship score (D-067) or anything else in the game.

**Who knows what.**
- **What they know about the player.** Each character has `knows_player`: nothing, by sight, by name or by reputation. Code sets it from the extractor's report: met, introduced, or heard about them. A stranger never uses the player's name before they know it.
- **Who holds a secret.** Every secret (a character's `secret` from D-068, and hidden parts of lore entries) has `known_by`: character IDs, or "common in <place ID>". Code adds an ID when the extractor reports that someone was told or found out.
- **What each person is given.** The intent and narrator briefs list, under each present person, only their own sheet, the secrets they hold, and what they know about the player. Someone else's hidden fields are never listed under them. The prompt says a person acts only on what is listed under them.
- A secret reaches the page only when the player touches it; then the person deflects, evades or lies in character, unless a roll or the relationship says otherwise.

**Numbers in code.** The 25-word limit and the stance words are constants.

**Why:** Andreas wants people who feel alive and consistent. A short mind line each turn makes them react to the moment and remember what just happened, without a new model call. Keeping track of who knows what stops people from knowing things they couldn't, which is the most common way NPCs break the spell.

**Status:** accepted

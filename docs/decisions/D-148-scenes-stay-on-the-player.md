# D-148 · Scenes stay on the player's business

**Date:** 2026-12-16

**Amends:** D-070 (people's minds), D-071 (the narrator's style).

**Decision:**
- **The extractor reports, code decides.** While anyone but the PCs is present, the extractor may add a `focus` report, each part with a short quote from the narration: who cut in unaddressed and pulled the scene off the player's business (`cut_in`), a companion who listed the player's choices or asked what they do next (`listed`), and the question the narration ends on (`asked`). A quote not in the narration, someone not present, a "companion" who isn't one, or someone whose home is this place is dropped.
- **A small record per place.** Code keeps the counts on the campaign under `focus`, for the party's current place only. Moving to another place drops it.
- **Two in a row.** Someone who cut in on two turns running gets a line in the next brief: they go back to their own business and stay out until the player's words name them. One cut-in does nothing.
- **Companions don't list options.** A companion reported for listing choices gets one line next turn: they say what they would do, or do it.
- **Ignored questions.** While a question is open, the intent call gets an `ignored` field naming it. When the player's words leave it unanswered, the brief says to take it as answered and not ask again. The question is dropped either way after one turn.
- People who run the place (their home is here) never count; the extractor is also told to leave out whoever keeps order there or added something the player's business needed.

**Why:** Andreas chose this on 2026-12-16 from studying another AI game master. Without it, the only fix for chatty bystanders and option-listing companions would be more prompt text; golden rule 7 says to fix it with a code rule. This rules out keeping long histories of who said what.

**Status:** accepted

# D-181 · The narrator reads fewer, shorter older turns

**Date:** 2026-12-17

**Decision:** From the human's Data panel at turn 14 of a quiet dungeon walk, where "retrieved events" was a third of the narrator's input and none of the old turns mattered to the scene:
- **Memory search skips common words** such as "the", "you" and "into". Every narration has them, so a query that kept them matched every old turn and filled the search slots with noise. This applies to every role's search, so the intent model and the extractor get fewer noise hits too.
- **The narrator sees at most 2 older turns from search**, besides the story so far (D-085) and the last two turns in full (D-026).
- **Only turns newer than the story so far.** A turn the latest story so far already covers is left out; the story keeps what still matters from it. Before the first story is written, any older turn can be found.
- **Each older turn is cut to 60 words**, at a sentence end. Narration opens with the result of what the player did (D-022), so the opening is the part that holds the fact.
- People and places found by search are not changed.

**Why:** Quiet turns paid for about 1,200 tokens of unrelated old narration, about 0.25¢ a turn on the narrator, and old wording invited repeats the narrator is told to avoid. Rules out a new model call to pick memories. A short summary of each turn written by the extractor would trim more precisely; it needs a new stored field and a prompt change, so it is left for its own issue.

**Status:** accepted

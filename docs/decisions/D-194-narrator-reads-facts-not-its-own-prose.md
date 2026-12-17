# D-194 · The narrator reads facts about earlier turns, not its own prose

**Date:** 2026-12-17

**Amends:** D-026 (the narrator's memory always ends with the last two turns' narration) and D-181 (older turns cut to 60 words).

**Decision:**
- **One line a turn.** The extractor writes a plain line of at most 30 words saying what happened in the turn it reads: who did what and what changed. Code checks the length and stores it with the turn.
- **What the narrator sees.** In place of earlier narration, the narrator's memory shows these lines: for the last turns and for older turns found by search. For the last two turns it also gets the spoken lines, word for word, so a conversation carries on. Code picks the spoken lines out by the narrator's own dialogue format.
- **A turn with no line** (an old save, or a line code refused) falls back to a short cut of its narration, as D-181 does.
- **Unchanged.** The intent step still reads the last turn's narration, to understand what the player points at. The story so far (D-085) is still written from narration.
- **Left out:** turning a pack's place descriptions and openings into fact lists. That is pack work for its own issue.

**Why:** Andreas approved this on 2026-12-17 after the research report. A model copies the style of the prose in front of it more than the rules above it, so the narrator's own last turns kept pulling it back to ornate wording. D-181 saw this for older turns and named a short line per turn as the next step. A game master's notes are facts, not finished prose. It also costs less: two full turns are up to 400 words of input every turn.

**Status:** accepted

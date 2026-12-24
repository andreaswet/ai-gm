# D-272 · A failed roll the story told as a success is put right on the next turn

**Date:** 2026-12-24

**Builds on:** #867, where the next turn's brief sets right what the story showed and code refused.

**Decision:**
- Only on a turn where the player's own roll failed, the extractor is asked to quote the words that show it achieved all the same. No other turn is asked, and no model call is added.
- Code keeps the quote only when those words are in the narration, and passes it to the next brief once, with whatever else was refused.
- Nothing about the state changes: the rules already said it failed (golden rule 4). Only the story is corrected.

**Not in this:** a success told as a failure, and other heroes' rolls in the same turn.

**Why:** the narrator sometimes lets a failed roll work, and nothing noticed. The dice then didn't matter.

**Status:** accepted

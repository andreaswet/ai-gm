# D-256 · A treasure map can be found in pieces

**Date:** 2026-12-24

**Amends:** D-217 (adds steps between a vague rumour and an exact lead).

**Decision:**
- **A map in two to four pieces.** When the AI makes up a rumour, it may say that a torn map leads to the place. Such a lead is always vague. The rumour's circle starts wider, by one hex for each piece missing after the first.
- **Code counts the pieces.** The extractor reports a piece the party got, with which piece it is and a quote of the narration. Code refuses a piece for a place without such a map, a piece already held, and any piece past the map's count.
- **Each piece makes the circle smaller.** Code picks the new circle with seeded dice (golden rule 3), inside the old one, with the true spot inside but never at its middle. The last piece makes the lead exact.
- **A piece is not the spot.** On a turn that reports a piece, even one code refuses, the same report can't also make the lead exact through `spots_learned`. Later the party may still learn the spot another way, or come upon it, with pieces missing.
- **The AI offers pieces, code never places one.** They come as rewards, loot or something for sale, when the story has earned them.
- **False leads still work.** The last piece may point to a real place where the promise isn't true.
- **What the party knows stays known.** The count is kept on the place, not on an item, so a piece lost or sold later doesn't make the circle grow again.

**Why:** Andreas said yes (2026-12-24) to the ideas from the game research, this one among them: a treasure hunt then has steps, and gives a reason to visit other places. Counting in code keeps the hunt fair (golden rule 7). This rules out pieces placed by code or a random table, and an AI that says where the circle goes.

**Status:** accepted

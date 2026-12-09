# D-084 · A story so far for the narrator, and undo for the last turn

**Date:** 2026-12-09

**Decision:**
- **Story so far.** Every 5 turns (turn 5, 10, 15 ...) the intent model, the cheapest one, rewrites a running summary of the campaign from the previous summary and the narration of the last 5 turns. Recent events get the most room; older ones fade to a line, and only what still matters stays: deaths, promises and debts, enemies and allies made, clues, open goals and where the party has been. Code caps it at **250 words**; anything past the cap is cut at a sentence end (golden rule 7).
- The summary is the turn's own logged model call (role `summary`), so it needs no new table, replays from the log (golden rule 3), and goes away when its turn is undone. If the call fails, the turn is kept and the old summary stays.
- The narrator sees the latest summary at the top of its retrieved memory, before the people present, the search hits and the last two turns (D-026). It is memory, not state: it never changes the records (golden rule 4).
- **Search slots.** People already listed as present no longer take one of the eight search slots, and hits that rank the same go to the newer turn (finding 9, 2026-12-09 review).
- **Not more from the extractor.** The extractor's records already reach the narrator as people notes, jobs and promises. The summary fills the gap in the story itself at a fraction of the cost of a longer extractor output.
- **Undo.** The play page has an "Undo last turn" button, behind a confirm step. It removes the latest saved turn: its event, and the records it wrote go back to how they were. The state is rebuilt from the start state and the remaining turns' logged deltas. It can be pressed again to go back further, one turn at a time. It is refused while a roll is waiting.
- A turn played again after undo has the same seed, so the dice fall the same way. Undo fixes a bad record or a bad narration, not an unlucky roll.
- The money spent on an undone turn leaves the campaign's cost total, as it would for a failed turn (finding 11).

**Cost:** the narrator reads up to about 330 more tokens a turn, uncached: about 0.07¢. The summary call is about 2,000 tokens in and 350 out on the intent model every 5 turns: under 0.01¢ a turn. Present people no longer repeated as search hits saves a little. Net about +0.06¢ a turn, so about 2.1¢ today and 2.5 to 2.7¢ once all rules are built. Undo costs nothing.

**Why:** Andreas approved both on 2026-12-09, with a fixed word limit and older events fading so only the most important ones stay. Before this, the narrator found old turns only through shared words (finding 9), and one bad turn stayed in a campaign for good (finding 10).

**Status:** accepted

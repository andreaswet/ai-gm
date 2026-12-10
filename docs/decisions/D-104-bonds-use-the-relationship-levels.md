# D-104 · Bonds between PCs use the seven relationship levels

**Date:** 2026-12-10

**Amends:** D-102 (the "Living bonds" word ladder).

**Decision:**
- A bond between two PCs uses the same score and the same seven levels as an NPC's relationship with a PC (D-032, D-067): Hostile, Unfriendly, Wary, Neutral, Warm, Friendly, Close, on a score from −100 to +100 with the same ranges.
- It is priced by the same D-067 rules: kind of act, how they knew, repeats wear off, depth, betrayal and defining acts, slow repair, one change per pair per turn. Code shares the constants in `pipeline/relations.py`; it doesn't keep a second table.
- A bond starts at Neutral (0). At creation the player may set a different starting level to fit the starting bond line.
- D-102's word ladder (rival to close) and its "one step a turn" limit are dropped. Everything else in D-102 stands.

**Why:** Andreas asked for one scale for every relationship (2026-12-10), so the levels mean the same thing whoever they're between, and the code reuses one set of numbers (golden rule 8).

**Status:** accepted

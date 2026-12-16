# D-147 · Old acquaintances come back on their own

**Date:** 2026-12-16

**Amends:** D-032 (a character's last known place), D-071 (quiet scenes).

**Decision:**
- **Code keeps when.** When a named character parts from the party, code saves the game day as `last_day`, next to D-032's `last_place`. Only code writes it. People who parted before this was built have no day and don't come back this way.
- **Once a game day.** On the first turn of a day that is not a fight and not a quiet scene (the intent model says `quiet` for rest, meals, sleep, training, easy travel or a tender scene, D-071), code rolls with the turn's dice: one chance in 3 that someone comes back. It picks one person the player knows, alive, absent, and parted at least 7 days ago. A quiet turn waits for the next one; a fight waits too, and so does a pressed button (no intent call to ask). The intent is asked `quiet` on every turn with a game clock, so a sleep that crosses into a new day is still asked. Days and chance are constants in `pipeline/returns.py`.
- **How they come back.** Hostile or unfriendly scores, or a promise the player broke, always mean a **grudge**: they are here and haven't forgotten, and nobody fights unless the player starts it. Otherwise code picks among **word** (a letter or traveller with news and one small ask), **visit** (they come looking for the player; needs a warm or better score) and **meeting** (they cross paths on their own business; only when their last place or home is in the same nearest region as the party, not just the same world).
- **Code moves them.** A meeting, visit or grudge puts them in the scene; word moves nobody. The narrator gets one line with who, how long ago, where they last met, and the kind.

**Why:** Andreas chose this on 2026-12-16 from studying another AI game master. People met weeks ago vanish today unless the player goes back to them; bringing them back from code's records keeps the world consistent (golden rule 7) without the AI inventing returns. This rules out returns more than once a day and returns of the dead.

**Status:** accepted

# D-424 · Four settings and a number for every ship

**Date:** 2026-12-28

**Amends:** D-423, where a vessel had a paint scheme and one number for wear. The rest of it stands.

**Andreas decided (2026-12-28):** "keep paint schemes, weathering, sail condition and flags independently configurable", and "randomise the position and shape of sail repairs between individual ships".

**Every ship model has four settings, and none of them changes another:**
- paint: the colours of the side, trim, stern and inside;
- wear: hull, deck and guns, from just painted to neglected;
- sails: their condition, on the same scale;
- flag: ensign, jack and pennant together, or none.

**Every ship also has a number of her own, 0 or higher.** It decides where her sail repairs are, and their size and cut. The same number always gives the same repairs, on every computer, so players can recognise a ship they have met. When ships are saved in the game, the number is saved with them.

**Also part of the standard now:** barrels and other heavy things on deck are roped or chocked, and flags and pennants bend softly, without sharp folds.

**Why:** a clean ship with old sails, or a merchant's paint under a black flag, says something about her story, and it costs no new model.

**Where things are:** `ships/STANDARD.md` and `ships/sloop/README.md` in the project files.

**Status:** accepted

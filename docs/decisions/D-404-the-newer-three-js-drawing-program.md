# D-404 · The 3D uses three.js's newer drawing program

**Date:** 2026-12-28

**Completes:** D-402, which left this choice to the speed test (#1293).

**Decision:** Andreas chose the newer of three.js's two drawing programs, `WebGPURenderer`, on 28 December. Special materials such as the sea are written in its shader language (TSL), once, for the browser and the app.
- **It draws with WebGPU, and with WebGL 2 where that is missing.** Both must work, so no feature may need WebGPU without a simpler stand-in.
- **What the first test showed** (one run on Andreas's iPhone, light files, 488 × 929 pixels): averages of 47 to 59 frames a second, against a target of 30. The older program was steadier (59 to 60) and loaded in 5 seconds instead of 11, though the newer one always ran first. The newer one stood still for about 3 seconds in all during the sea fight, worked out from its frame counts.
- **The stall was gone in the second test** (one run, same phone and size, after we removed two ways our own code made pauses): the sea fight's slowest moments rose from 2 to 58 frames a second. Both fixes went in together, so which one mattered is not known.

  | View | Average | Slowest moments | Sharper: average | Sharper: slowest |
  |---|---|---|---|---|
  | Whole island | 60 | 35 | 60 | 41 |
  | Sea fight | 60 | 58 | 60 | 55 |
  | Ten ships | 59 | 26 | 60 | 56 |

- **Phones draw the sharper picture as standard:** 780 × 1486 pixels on this phone, about two and a half times as many as before. Claude chose this from the numbers, and Andreas can change it. The sharper run stayed above the target of 30 throughout, while ten ships in the lighter one dipped to 26. The sharper run came last, so the table doesn't show that sharper is faster. Weaker phones can drop to the lighter size.
- **No computer has been measured.** Andreas said on 28 December that theirs runs this easily and needs no check, so the computer targets in #1293 are an expectation, not a result. The graphics level must therefore be easy to turn down in both versions.
- **Habits the game keeps from this:**
  - Pieces that look alike share one material recipe and bring only their own picture.
  - A light's shadow is never switched on or off while playing.
  - What a view can reach is loaded and drawn once before the view is shown.
- **Looked at again only if** a computer or phone shows a serious problem with it that we can't fix.

**Why:** Water and effects are written differently for each program, so changing later means writing them again. The newer one can give the graphics card heavier work, and three.js's newest light effects are made for it. This accepts a younger program that needs more care, and rules out writing effects for both.

**Untested:** any computer with a graphics card, a laptop without one, the Windows app on Windows, Android phones and older iPhones. If the look is good enough to build on is still Andreas's to say.

**Status:** accepted

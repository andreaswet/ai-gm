# D-404 · The 3D uses three.js's newer drawing program

**Date:** 2026-12-28

**Completes:** D-402, which left this choice to the speed test (#1293).

**Decision:** Andreas chose the newer of three.js's two drawing programs, `WebGPURenderer`, on 28 December. Special materials such as the sea are written in its shader language (TSL), once, for the browser and the app.
- **It draws with WebGPU, and with WebGL 2 where that is missing.** Both must work, so no feature may need WebGPU without a simpler stand-in.
- **What the first test showed** (one run on Andreas's iPhone, light files, 488 × 929 pixels): averages of 47 to 59 frames a second, against a target of 30. The older program was steadier (59 to 60) and loaded in 5 seconds instead of 11, though the newer one always ran first. The newer one stood still for about 3 seconds in all during the sea fight, worked out from its frame counts.
- **What caused the phone's stall is not known.** On our test machine we found two ways our own code made pauses, and removed both: every material was prepared again when the view changed, and a new piece of ground arrived in the middle of the sea fight. The next phone test shows if the stall is gone.
- **Habits the game keeps from this:**
  - Pieces that look alike share one material recipe and bring only their own picture.
  - A light's shadow is never switched on or off while playing.
  - What a view can reach is loaded and drawn once before the view is shown.
- **Looked at again only if** a computer or the repeated phone test shows a serious problem with it that we can't fix.

**Why:** Water and effects are written differently for each program, so changing later means writing them again. The newer one can give the graphics card heavier work, and three.js's newest light effects are made for it. This accepts a younger program that needs more care, and rules out writing effects for both.

**Not known yet:** speed on a computer with a graphics card, and the phone's result after the fix.

**Status:** accepted

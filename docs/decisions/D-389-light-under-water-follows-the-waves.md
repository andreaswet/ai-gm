# D-389 · The light under water follows the waves

**Date:** 2026-12-26

**Decision:** In the 3D view, the net of light on the bottom of shallow water is worked out from the waves that are drawn above it. Andreas, 26 December 2026, about the paper below: "I'd like you to carefully read this paper about water rendering and learn from it", and then "Resume this job and apply this new knowledge."

**Where the method comes from:** Cem Yuksel and John Keyser, "Fast Real-time Caustics from Height Fields" (2009). It doesn't follow the light down from the surface. For each spot of the bottom it looks at the small stretch of surface that can send light there, and adds that light up.

**What we do differently, and why:**
- **Each spot of the bottom has its own depth.** The paper has one flat floor. A beach slopes. Checked against following 38 million rays down on to a sloping bottom: the two nets agree (correlation 0.88 to 0.95), and less than 2 in 100 of the light is lost.
- **A patch of light grows as the waves spread it.** The paper's patches keep their size, which leaves a grid of dots between the lines on a coarse picture.
- **We look round the place where the waves really send the light from**, not where still water would. A smaller stretch is then enough.
- **The sum is done in one pass, not two.** The paper's first pass writes seven numbers for each pixel, to save looks. A canvas shader in Godot writes four. The whole sum is cheap enough as it is: drawn by a processor alone, at 1440 by 900, the net takes 17 to 19 of about 210 to 300 milliseconds. On a real graphics card it hasn't been measured yet.
- **The smallest ripples hardly count.** With them the net breaks up into fine threads. In photographs from the Bahamas it has wide meshes and thin lines.

**What it doesn't do:** Deeper than 1.28 m the net keeps the shape it has there, and only fades. Steep rocks and what stands in the water get the net of the ground beside them. Light that waves throw up on a hull is not part of it. The water of finished places keeps its repeating picture until those places are worked on.

**Also decided here:** the bottom of the sea is pale coral sand, so the shallows are as pale as in photographs from the Bahamas, and closer to the approved harbour (D-325).

**Why:** A picture that repeats has nothing to do with the waves above it. This rules out going back to one for the sea on a map, and it rules out changing the waves in the water's shader alone, because then the net would no longer fit them.

**Status:** superseded by D-398

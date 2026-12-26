# D-362 · In a finished place, light from around is worked out beforehand

**Date:** 2026-12-25

**Builds on:** D-323 (one shared light in both renderers) and D-359 (a finished place is one file). For #1097, #1064 and #1065.

**Decision:**
- **The sun or the moon and its shadows are drawn as the game runs.** So everything that moves throws a shadow on a place, and a cloud's shadow passes over it.
- **What the sky, the ground and the walls throw on a surface is worked out once,** when the place is made, for day and for night. Dusk uses the night's. So is the light of the lamps, with their shadows.
- **It is kept in the corners of the shapes,** beside the marks for wear and dirt, not in pictures of light. README.md in `fight3d/` has the format.
- **Figures don't get it.** They take the sky's light as before, and the lamps' by distance only. At night and in the shade they get a little more than their share, so that they can be found at a glance.
- **At most 24 lamps light a board,** the nearest ones.

**Why:** the approved harbour (D-325) owes most of its look to this light, and the browser's renderer can't work it out while the game runs. Our shapes are fine enough that their corners hold it well, and pictures of light would be larger than the shapes. This rules out Godot's own light maps, global illumination and lamps with live shadows in places, for both renderers, so that a place looks the same in the browser and on a desktop. The desktop may add to it later (D-359's places don't change for that).

**Status:** accepted; amended by D-393 (not a browser project anymore)

# D-392 · People keep their own colours when the camera is close

**Date:** 2026-12-26

**Builds on:** D-377 (quieter days, darker nights in fights) and D-322 (the look).

**Decision:** The richer colours that D-377 gives people are for finding them from the fight camera, so they come with the distance. Within 8 metres of the camera a person has exactly the colours they were painted with. From there it rises, and at 16 metres and beyond it is D-377's number.

Hair, and whatever else is see-through between its strands, has a shader of its own beside the one for whole surfaces. It uses plain mipmaps and soft edges.

**Why:** Up close the extra richness turned the heroine's skin and straw-blonde hair orange by day and at dusk, and Andreas had approved her colours without it. The fight camera normally stands further away than 16 metres, so the fights that Andreas picked for D-377 look the same. This rules out painting people paler to make up for the light. The sharper filter that suits walls and clothes left a pattern of dots in hair, because hair pictures are stretched along the strands.

**Status:** superseded by D-398
